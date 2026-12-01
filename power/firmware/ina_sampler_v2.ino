// INA219 x3 sampler, 500 Hz, binary frames over USB serial. (v2: + time-sync input, see below)
//
// Time sync: a wire from a 3.3 V GPIO of the device under test (Jetson 40-pin / RPi5 GPIO) to SYNC_PIN. Every edge
// is time-stamped in the interrupt with esp_timer_get_time(), the same clock as the sample timestamps, and sent as a
// type-4 frame. The device toggles the pin at the start and at the end of a run and logs its own CLOCK_MONOTONIC
// at each toggle; sync_fit.py then fits offset and drift between the two clocks. Common ground between the two
// boards is required. The pin has an internal pull-down, so an unconnected pin stays low.
// Board: ESP32 Dev Module (arduino-esp32 core 3.x). SDA = GPIO32, SCL = GPIO33.
//
// Design:
//  - A hardware timer fires every PERIOD_US and wakes the sampler task (core 1, top priority).
//  - The sampler task reads shunt + bus from the three sensors and puts one Sample in a queue.
//  - The writer task (core 0) sends the queue as binary frames. It also reads host commands.
//  - Raw register values are sent; conversion to mA / V / mW is done on the host.
//
// Host commands (single bytes): 'G' = start (resets seq), 'X' = stop, 'M' = marker.
//
// Frame: 0xAA 0x55 | type (1) | len (1) | payload (len) | crc8 over type,len,payload
//   type 1 sample : u32 t_us, u32 seq, i16 shunt[3], u16 bus[3], u16 dur_us, u8 err
//   type 2 marker : u32 t_us, u16 id
//   type 3 status : u32 t_us, u32 dropped, u32 missed, u16 max_dur_us, u32 sync_dropped   (once per second)
//   type 4 sync   : u32 t_us, u8 level   (one frame per edge on the SYNC input pin, time taken in the interrupt)
// Sensor order = RPI5 (0x40), JETSON (0x41), CAMERA (0x44).
// err bit i set = read of sensor i failed in that cycle.
#include <Arduino.h>
#include <Wire.h>
#include <esp_timer.h>
#include <driver/gpio.h>

static const int      SDA_PIN      = 32;
static const int      SCL_PIN      = 33;
static const int      SYNC_PIN     = 25;          // input, 3.3 V logic ONLY (ESP32 pins are not 5 V tolerant)
static const int      SYNC_QUEUE   = 64;
static const uint32_t I2C_HZ       = 400000;
static const uint32_t SERIAL_BAUD  = 921600;      // must match the host script
static const uint32_t PERIOD_US    = 2000;        // 500 Hz
static const uint8_t  ADDRS[3]     = {0x40, 0x41, 0x44};
static const char*    ROLES[3]     = {"RPI5", "JETSON", "CAMERA"};
static const uint16_t CONFIG_VALUE = 0x399F;      // 32 V, gain /8, 12-bit, shunt + bus continuous
static const uint8_t  REG_CONFIG = 0x00, REG_SHUNT = 0x01, REG_BUS = 0x02;
static const int      QUEUE_LEN    = 512;         // about 1 s of samples

struct __attribute__((packed)) Sample {
  uint32_t t_us;
  uint32_t seq;
  int16_t  shunt[3];
  uint16_t bus[3];
  uint16_t dur_us;
  uint8_t  err;
};

struct __attribute__((packed)) SyncEvt {
  uint32_t t_us;
  uint8_t  level;
};

static QueueHandle_t g_syncQueue;
static volatile uint32_t g_syncDropped = 0;
static hw_timer_t*   g_timer;
static TaskHandle_t  g_samplerTask;
static QueueHandle_t g_queue;
static volatile bool     g_running   = false;
static volatile bool     g_resetSeq  = false;
static volatile uint32_t g_tickTime  = 0;
static volatile uint32_t g_dropped   = 0;   // queue full
static volatile uint32_t g_missed    = 0;   // timer ticks the sampler did not serve in time
static volatile uint16_t g_maxDur    = 0;

// ---------------------------------------------------------------- I2C helpers
static bool writeReg(uint8_t addr, uint8_t reg, uint16_t val) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write((uint8_t)(val >> 8));
  Wire.write((uint8_t)(val & 0xFF));
  return Wire.endTransmission() == 0;
}

static bool readReg(uint8_t addr, uint8_t reg, uint16_t &val) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)addr, 2) != 2) return false;
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  val = ((uint16_t)hi << 8) | lo;
  return true;
}

static bool configureAll(bool verbose) {
  bool ok = true;
  for (int i = 0; i < 3; i++) {
    uint16_t back = 0;
    bool w = writeReg(ADDRS[i], REG_CONFIG, CONFIG_VALUE);
    bool r = readReg(ADDRS[i], REG_CONFIG, back);
    bool good = w && r && back == CONFIG_VALUE;
    if (!good) ok = false;
    if (verbose) Serial.printf("  0x%02X %-6s config %s (read back 0x%04X)\r\n",
                               ADDRS[i], ROLES[i], good ? "OK" : "FAILED", back);
  }
  return ok;
}

// ---------------------------------------------------------------- timer + sampler
void IRAM_ATTR onTimer() {
  if (!g_running) return;
  g_tickTime = (uint32_t)esp_timer_get_time();
  BaseType_t hp = pdFALSE;
  vTaskNotifyGiveFromISR(g_samplerTask, &hp);
  if (hp) portYIELD_FROM_ISR();
}

void IRAM_ATTR onSync() {
  SyncEvt e;
  e.t_us = (uint32_t)esp_timer_get_time();
  e.level = (uint8_t)gpio_get_level((gpio_num_t)SYNC_PIN);
  BaseType_t hp = pdFALSE;
  if (xQueueSendFromISR(g_syncQueue, &e, &hp) != pdTRUE) g_syncDropped++;
  if (hp) portYIELD_FROM_ISR();
}

static void samplerTask(void*) {
  uint32_t seq = 0;
  for (;;) {
    uint32_t n = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);   // n > 1 means ticks were missed
    if (!g_running) continue;
    if (g_resetSeq) { seq = 0; g_resetSeq = false; }
    if (n > 1) g_missed += (n - 1);

    Sample s;
    s.t_us = g_tickTime;
    s.seq = seq++;
    s.err = 0;
    uint32_t t0 = (uint32_t)esp_timer_get_time();
    for (int i = 0; i < 3; i++) {
      uint16_t sh = 0, bu = 0;
      bool ok = readReg(ADDRS[i], REG_SHUNT, sh) && readReg(ADDRS[i], REG_BUS, bu);
      if (!ok) s.err |= (1 << i);
      s.shunt[i] = (int16_t)sh;
      s.bus[i] = bu;
    }
    uint32_t dur = (uint32_t)esp_timer_get_time() - t0;
    s.dur_us = dur > 65535 ? 65535 : (uint16_t)dur;
    if (s.dur_us > g_maxDur) g_maxDur = s.dur_us;
    if (xQueueSend(g_queue, &s, 0) != pdTRUE) g_dropped++;
  }
}

// ---------------------------------------------------------------- serial writer
static uint8_t crc8(const uint8_t* d, size_t n) {
  uint8_t c = 0;
  while (n--) {
    c ^= *d++;
    for (int i = 0; i < 8; i++) c = (c & 0x80) ? (uint8_t)((c << 1) ^ 0x07) : (uint8_t)(c << 1);
  }
  return c;
}

static void sendFrame(uint8_t type, const void* payload, uint8_t len) {
  uint8_t buf[4 + 40 + 1];
  buf[0] = 0xAA; buf[1] = 0x55; buf[2] = type; buf[3] = len;
  memcpy(buf + 4, payload, len);
  buf[4 + len] = crc8(buf + 2, 2 + len);
  Serial.write(buf, 5 + len);
}

static void handleCommand(int c) {
  static uint16_t markerId = 0;
  if (c == 'G') {
    g_running = false;
    vTaskDelay(pdMS_TO_TICKS(10));          // let a running cycle finish
    configureAll(false);
    xQueueReset(g_queue);
    g_dropped = 0; g_missed = 0; g_maxDur = 0;
    g_resetSeq = true;
    g_running = true;
  } else if (c == 'X') {
    g_running = false;
  } else if (c == 'M') {
    struct __attribute__((packed)) { uint32_t t; uint16_t id; } m;
    m.t = (uint32_t)esp_timer_get_time();
    m.id = markerId++;
    sendFrame(2, &m, sizeof m);
  }
}

static void writerTask(void*) {
  Serial.setTxBufferSize(8192);
  Serial.begin(SERIAL_BAUD);                // started here so the UART interrupt lives on core 0
  delay(200);
  Serial.printf("\r\nINA sampler ready, %lu us period, %lu baud\r\n",
                (unsigned long)PERIOD_US, (unsigned long)SERIAL_BAUD);
  uint32_t lastStatus = millis();
  for (;;) {
    while (Serial.available()) handleCommand(Serial.read());
    SyncEvt e;
    while (xQueueReceive(g_syncQueue, &e, 0) == pdTRUE) sendFrame(4, &e, sizeof e);   // sent first: small and urgent
    Sample s;
    int sent = 0;
    while (sent < 32 && xQueueReceive(g_queue, &s, sent == 0 ? pdMS_TO_TICKS(5) : 0) == pdTRUE) {
      sendFrame(1, &s, sizeof s);
      sent++;
    }
    if (millis() - lastStatus >= 1000) {
      lastStatus += 1000;
      struct __attribute__((packed)) { uint32_t t; uint32_t dropped; uint32_t missed; uint16_t maxd; uint32_t sdrop; } st;
      st.t = (uint32_t)esp_timer_get_time();
      st.dropped = g_dropped; st.missed = g_missed; st.maxd = g_maxDur; st.sdrop = g_syncDropped;
      sendFrame(3, &st, sizeof st);
    }
  }
}

// ---------------------------------------------------------------- setup / loop
void setup() {
  Wire.begin(SDA_PIN, SCL_PIN);             // on core 1, so the I2C interrupt lives next to the sampler
  Wire.setClock(I2C_HZ);
  g_queue = xQueueCreate(QUEUE_LEN, sizeof(Sample));
  g_syncQueue = xQueueCreate(SYNC_QUEUE, sizeof(SyncEvt));
  pinMode(SYNC_PIN, INPUT_PULLDOWN);
  attachInterrupt(digitalPinToInterrupt(SYNC_PIN), onSync, CHANGE);
  xTaskCreatePinnedToCore(samplerTask, "sampler", 4096, nullptr, configMAX_PRIORITIES - 2, &g_samplerTask, 1);
  xTaskCreatePinnedToCore(writerTask, "writer", 6144, nullptr, 2, nullptr, 0);
  g_timer = timerBegin(1000000);            // 1 MHz tick
  timerAttachInterrupt(g_timer, &onTimer);
  timerAlarm(g_timer, PERIOD_US, true, 0);  // auto-reload
}

void loop() {
  vTaskDelay(portMAX_DELAY);
}
