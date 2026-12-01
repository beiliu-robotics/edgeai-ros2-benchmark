# ESP32 firmware

`ina_sampler_v2.ino` (sha256 `01276cbde545a015666fe4045584be502cd19faf0bcb84e669cc46fe784f51f7`) was flashed once,
on 2026-10-28 (Arduino IDE, board "ESP32 Dev Module"), and not changed afterwards: all power data of the thesis were
recorded with this firmware. It samples three INA219 sensors (I2C 0x40 RPi5, 0x41 Jetson, 0x44 camera) at 500 Hz.
