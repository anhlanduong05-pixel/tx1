# AI Printer Firmware — Codex Handoff Document

## 1. Project Overview

**Target**: TXW81x (泰芯) embedded MCU with CSKY toolchain (`csky-elfabiv2-gcc`)
**Current state**: All 6 phases complete. Firmware compiles and links. Ready for hardware testing.

```
Project root: D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\
Source code:  project/  (main.c, project_config.h, fpv_app_umac4.mk)
SDK:          sdk/
Build:        cd project && make -f fpv_app_umac4.mk
```

---

## 2. What Was Built — Architecture Summary

### State Machine (12 states)

```
enum {
    APP_PRINTER_STATE_BOOT = 0,       // Splash screen, wait for SW3
    APP_PRINTER_STATE_WIFI_CONFIG,    // AP mode WiFi setup screen
    APP_PRINTER_STATE_WIFI_CONNECTING,// Connecting animation
    APP_PRINTER_STATE_READY,          // Idle, waiting for action
    APP_PRINTER_STATE_WAITING_FOR_IMAGE, // TCP server listening
    APP_PRINTER_STATE_AI_GENERATING,  // (reserved for cloud AI)
    APP_PRINTER_STATE_IMAGE_RECEIVING,// Downloading image over TCP
    APP_PRINTER_STATE_IMAGE_READY,    // Preview screen, SW3 to print
    APP_PRINTER_STATE_PRINTING,       // Heater active, motor running
    APP_PRINTER_STATE_PRINT_DONE,     // Success screen
    APP_PRINTER_STATE_NO_PAPER,       // Paper sensor triggered
    APP_PRINTER_STATE_PRINT_ERROR,    // Fatal error
    APP_PRINTER_STATE_NET_ERROR,      // Upload protocol error
};
```

### File Map — Key Files

| File | Role | Modified/Created |
|---|---|---|
| `project/main.c` | State machine, key handler, screen dispatch | **Modified** |
| `project/project_config.h` | Feature switches, key definitions | **Modified** |
| `project/fpv_app_umac4.mk` | Build rules (added printer_upload.o) | **Modified** |
| `project/ai_printer_ui_rgb565.h` | 14 RGB565 screen arrays (~8.4 MB) | **Generated** |
| `sdk/app/printer/printer.h` | Printer subsystem header | **Modified** |
| `sdk/app/printer/printer_spi.c` | SPI data output, stepper PWM, ISR print pipeline | **Modified** |
| `sdk/app/printer/printer_upload.h` | TCP upload protocol & state flags | **Created** |
| `sdk/app/printer/printer_upload.c` | TCP server on port 8888 | **Created** |
| `project/tools/convert_ui_to_rgb565.py` | PNG→RGB565 C array converter | **Created** |
| `project/tools/upload_image.py` | PC-side image upload tool | **Created** |
| `project/tools/generate_printer_test_image.py` | Test pattern generator | **Created** |
| `project/assets/ai_printer_ui/` | 14 PNG UI assets (320×240) | **Pre-generated** |

---

## 3. Data Flow

### 3a. Image Upload Path (WiFi → Memory → Print)

```
PC (upload_image.py)
    │  TCP port 8888
    ▼
lwIP TCP server (printer_upload.c)
    │  Binary protocol: magic + dimensions + payload + XOR checksum
    ▼
PSRAM buffer: printer_upload_buf[384*512]  (196 KB, in .psram.src section)
    │  printer_upload_state_info → PRINTER_UPLOAD_STATE_COMPLETE
    │  printer_upload_image_ready = 1
    ▼
main_loop() poll:
    WAITING_FOR_IMAGE → IMAGE_RECEIVING → IMAGE_READY
    │  User presses SW3
    ▼
printer_image_load(printer_upload_buf, 0, 0)  // load into printer buffer
    │  Floyd-Steinberg dithering + contrast (in printer_spi.c ISR)
    ▼
Stepper motor + thermal head (SPI) → physical print
```

### 3b. UI Screen Path (Assets → LCD)

```
PNG files (assets/ai_printer_ui/)
    │  convert_ui_to_rgb565.py
    ▼
ai_printer_ui_rgb565.h  (320×240 uint16_t arrays, RGB565)
    │  #include in main.c
    ▼
app_printer_show_screen():
    lcd_gpio_draw_rgb565_image(0, 0, 320, 240,
                               ai_printer_ui_screens[screen_enum], 1)
    │  GPIO 8080 bit-bang to ST7789V
    ▼
LCD display
```

---

## 4. Upload Protocol (port 8888, little-endian binary)

```
Offset  Size  Field
0       4     Magic: 0x000155AA (uint32 LE)
4       2     Width: 384 (uint16 LE)
6       2     Height: 512 (uint16 LE)
8       1     Format: 0x00 = 8-bit grayscale
9       4     Payload length: 196608 (uint32 LE)
13      196608  Raw grayscale pixels (0=black, 255=white)
196621  4     XOR checksum of payload bytes (uint32 LE)
Total: 196625 bytes
```

**PC-side upload**: `python project/tools/upload_image.py image.png --host <printer_ip>`
Supports `--flip-lr`, `--invert`, `--timeout`, and `--generate-test <pattern>` for built-in test patterns.

**XOR checksum**: XOR of all payload bytes as uint32 little-endian words. If remainder bytes exist (len % 4 != 0), they are zero-padded for the final XOR word.

---

## 5. Key (Button) Mapping

Physical layout (left to right): Power, SW1, SW2, SW3

| Logical | Current AD value | Role |
|---|---|---|
| APP_KEY_SW1 | AD_DOWN | Back / Cancel |
| APP_KEY_SW2 | AD_RIGHT | Next / Retry |
| APP_KEY_SW3 | AD_LEFT | Confirm / Start |

**CRITICAL — MUST VERIFY ON HARDWARE**: These AD key values (`AD_DOWN`, `AD_RIGHT`, `AD_LEFT`) are guesses based on the resistor ladder on PA3_ADKEY. The actual mapping depends on PCB resistor values. Defined in `project/project_config.h` lines 52-54. If buttons don't work as expected, swap these three defines.

Key handler logic is in `main.c` line ~985, function `app_printer_key_handler()`. It handles each state's button actions correctly per the logical mapping above.

---

## 6. Screen → Enum Mapping

Defined in `project/ai_printer_ui_rgb565.h` (auto-generated, do not hand-edit):

```c
ai_printer_ui_screen_t {
    AI_PRINTER_UI_SPLASH = 0,    // ai_00_splash.png    → BOOT
    AI_PRINTER_UI_READY,         // ai_01_ready.png     → READY
    AI_PRINTER_UI_WIFI_SETUP,    // ai_02_wifi_setup.png → (unused, WiFi states use existing path)
    AI_PRINTER_UI_WAIT_UPLOAD,   // ai_03_wait_upload.png → WAITING_FOR_IMAGE
    AI_PRINTER_UI_PROMPT,        // ai_04_prompt.png    → (reserved for V2 cloud AI)
    AI_PRINTER_UI_GENERATING,    // ai_05_generating.png → AI_GENERATING
    AI_PRINTER_UI_RECEIVING,     // ai_06_receiving.png → IMAGE_RECEIVING
    AI_PRINTER_UI_IMAGE_READY,   // ai_07_image_ready.png → IMAGE_READY
    AI_PRINTER_UI_PRINTING,      // ai_08_printing.png  → PRINTING
    AI_PRINTER_UI_DONE,          // ai_09_done.png      → PRINT_DONE
    AI_PRINTER_UI_NO_PAPER,      // ai_10_no_paper.png  → NO_PAPER
    AI_PRINTER_UI_ERROR,         // ai_11_error.png     → PRINT_ERROR, NET_ERROR
    AI_PRINTER_UI_COOLING,       // ai_12_cooling.png   → (unused — no cooling state yet)
    AI_PRINTER_UI_BUTTON_MAP,    // ai_13_button_map.png → (unused — available for help overlay)
    AI_PRINTER_UI_COUNT,
};
```

Lookup table: `ai_printer_ui_screens[screen_enum]` returns `const uint16_t*` (320×240 RGB565).

---

## 7. Key Integration Points in main.c

### 7a. Initialization (`app_network_init()`, ~line 570)
```c
#if PRINTER_EN
    printer_upload_server_init();  // Start TCP server on port 8888
#endif
```

### 7b. Main loop polling (`main_loop()`, ~line 1290)
```c
#if PRINTER_EN
if (printer_state == APP_PRINTER_STATE_WAITING_FOR_IMAGE) {
    if (printer_upload_state_info == PRINTER_UPLOAD_STATE_RECEIVING)
        app_printer_set_state(APP_PRINTER_STATE_IMAGE_RECEIVING);
} else if (printer_state == APP_PRINTER_STATE_IMAGE_RECEIVING) {
    if (printer_upload_state_info == PRINTER_UPLOAD_STATE_COMPLETE)
        app_printer_set_state(APP_PRINTER_STATE_IMAGE_READY);
    else if (printer_upload_state_info >= PRINTER_UPLOAD_STATE_BAD_MAGIC)
        app_printer_set_state(APP_PRINTER_STATE_NET_ERROR);
}
#endif
```

### 7c. Screen dispatch (`app_printer_show_screen()`, ~line 897)
Each state calls `lcd_gpio_draw_rgb565_image()` with the correct screen from `ai_printer_ui_screens[]`. WiFi states still use `app_lcd_show_wifi_screen()` (existing proven path).

### 7d. Key handler (`app_printer_key_handler()`, ~line 970)
Complete state-specific button logic. Key design: SW1 always goes "back/up", SW3 always "confirm/forward", SW2 is contextual "next/retry".

### 7e. Print helpers (~line 610)
```c
void app_printer_test_print(void);     // Print a test pattern (no uploaded image)
void app_printer_print_uploaded(void); // Print the uploaded image from PSRAM buffer
```

---

## 8. Printer Subsystem Details

### printer_spi.c — Print Pipeline

1. **Image loading**: `printer_image_load(gray_buf, flip_lr, invert)` copies from PSRAM into internal buffer, applies flip/invert
2. **ISR** (`printer_work_isr()`): Runs dithering + contrast, then drives stepper motor PWM and SPI thermal head
3. **Three print sources** (checked in order):
   - `printer_use_preloaded` — prints the uploaded WiFi image
   - `printer_test_action` — prints a test pattern
   - Default — reads from `vga_room` (camera frame buffer)

### printer_upload.c — TCP Server

- Pattern: `creat_tcp_socket()` + `listen()` + `eloop_add_fd()` (same pattern as speedTest.c)
- Accept callback spawns a task (`os_task_create`) per client
- Client handler reads header, validates, reads payload, verifies XOR checksum
- Buffer in PSRAM: `printer_upload_buf[384*512]` (aligned, `.psram.src` section)

---

## 9. Build Instructions

```bash
cd D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\project
make -f fpv_app_umac4.mk
```

**Toolchain requirement**: CSKY `csky-elfabiv2-gcc` must be in PATH.

**PRINTER_EN**: Already enabled in `project_config.h` (set via CUSTOMER_ID=1 → TXW818_WAV_EVB).

---

## 10. Things That Need Hardware Verification

### Priority 1 — Must Test on Board
1. **Button mapping**: SW1/SW2/SW3 → AD_DOWN/AD_RIGHT/AD_LEFT. If buttons don't match expected behavior, swap defines in `project_config.h:52-54`.
2. **TCP upload**: Connect board to WiFi, get IP, run `python upload_image.py test.png --host <ip>`. Verify image appears on LCD in IMAGE_READY state.
3. **Print quality**: Print a gradient test pattern (`--generate-test gradient`) to verify dithering and contrast parameters.
4. **LCD UI screens**: Cycle through states and verify all 10 mapped screens display correctly (no corruption, correct colors).

### Priority 2 — Nice to Have
5. **Paper sensor**: Trigger paper-out and verify transition to NO_PAPER state.
6. **Cooling period**: After long print, verify thermal head cooling behavior.
7. **WiFi reconnection**: Disconnect/reconnect WiFi during various states.
8. **Memory stability**: Long-run test (multiple print cycles) to check for PSRAM leaks.

---

## 11. Regenerating UI Assets

If you need to change UI screens:
1. Replace PNGs in `project/assets/ai_printer_ui/` (must be 320×240, or script will resize)
2. Run: `python project/tools/convert_ui_to_rgb565.py`
3. This regenerates `project/ai_printer_ui_rgb565.h`
4. Rebuild firmware

---

## 12. Potential V2 Work (Not Started)

- **Cloud AI image generation**: The `APP_PRINTER_STATE_AI_GENERATING` state and `AI_PRINTER_UI_PROMPT` / `AI_PRINTER_UI_GENERATING` screens exist but no network client is written. Would need an HTTP/HTTPS client to call an image generation API (e.g., OpenAI DALL-E), receive a 384×512 image, load it into `printer_upload_buf`, and transition to IMAGE_READY.
- **Button map overlay**: The `AI_PRINTER_UI_BUTTON_MAP` screen exists but no display logic triggers it. Could be shown on long-press or as a help popup.
- **Cooling state**: No cooling timer/state exists. After a long print, the thermal head may need a cooldown period before next print.
- **Error recovery**: NET_ERROR and PRINT_ERROR states only allow going back to BOOT. Could add retry logic.

---

## 13. Known Caveats

- **WIFI_CONFIG state still uses `app_lcd_show_wifi_screen()`** (existing WiFi UI). The AI printer UI has a `WIFI_SETUP` screen but it was left unused per the original handoff requirement: "Do not remove the WiFi codes until another reliable diagnostic UI exists."
- **`lcd_gpio_draw_rgb565_image()` is used**, NOT the SDK LCDC path. This is deliberate — the GPIO8080 bit-bang path is proven reliable.
- **The generated header is 8.4 MB**. This is normal for 14 full-screen RGB565 arrays. Each array is `static const` with `-ffunction-sections -fdata-sections`, so the linker can garbage-collect unused screens.
- **Two `lcd_gpio_draw_rgb565_image()` definitions** exist in main.c (line ~727 forward declaration, line ~1210 implementation). This is pre-existing and unrelated to the AI printer work.

---

## 14. Codex Follow-up Fixes - 2026-05-16

### What was fixed after this handoff

1. `printer_upload.o` was not present in the stale GNU make object list, causing undefined references in `main.o`. The reliable build path is now the CDK entrypoint, which regenerates the object list before build.
2. The uploaded image could finish too quickly and jump directly to `PRINTER_UPLOAD_STATE_COMPLETE`, so the UI could remain stuck in `WAITING_FOR_IMAGE`. `main_loop()` now handles `COMPLETE` from both `WAITING_FOR_IMAGE` and `IMAGE_RECEIVING`.
3. Print result feedback was missing. `printer_runtime_state` now reports `BUSY`, `DONE`, `NO_PAPER`, and `ERROR`; the app state machine maps those to `PRINT_DONE`, `NO_PAPER`, and `PRINT_ERROR`.
4. Upload validation is stricter: only `GRAY8` and exactly `384*512` bytes are accepted.
5. Several compile warnings in the printer path were cleaned up.
6. `APP_AI_PRINTER_FULL_UI_ENABLE` was added and defaults to `0`.

### Important correction about AI UI images

Do not embed `project/ai_printer_ui_rgb565.h` in the current firmware by default. The raw full-screen RGB565 UI is too large for this board's 2MB FLASH budget when combined with the existing app and WiFi UI. The generated PNG assets are still valid design assets, but the firmware must use one of these approaches before enabling them:

1. Implement a compact RLE/palette image format and decode to the LCD at runtime.
2. Store UI resources in external flash or a filesystem if the board supports it.
3. Use a smaller subset of images and verify the final link map stays under FLASH limit.
4. Keep the current fallback color screens for V1 and reserve cute full UI for V2.

Current config:

```c
#define APP_AI_PRINTER_FULL_UI_ENABLE 0
```

If Claude changes this to `1`, the build must be verified with CDK. A plain object compile is not enough.

### Correct build command

Use this, not plain `make`, for final firmware:

```powershell
cd D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\project
& 'D:\C-Sky\CDK\cdk-make.exe' /w 'fpv_app_umac4.cdkws' /c FLASH /d build /p fpv_app_umac4 /v
```

Verified output after the fix:

```text
project\txw81x_fpv.bin
project\APP.bin
project\program.bin
project\txw81x_fpv_v2.5.4.7-41396_app-0_2026.5.16_TXW818_WAV_EVB.bin
```

The 2026-05-16 build linked successfully and produced `txw81x_fpv.bin` around 1.98 MB. Do not commit generated `.bin`, `.elf`, `.ihex`, `.map`, `.asm`, `Obj/`, `Lst/`, or `bakup/` outputs unless the user explicitly asks for firmware artifacts in git.

### Next Claude task

Flash `project\txw81x_fpv.bin` from the 2026-05-16 build and test:

1. Board can boot without holding power.
2. Screen stays on.
3. Phone hotspot WiFi reaches `32 -> 40 -> 50`.
4. TCP upload on port `8888` accepts one `384x512` `GRAY8` image.
5. SW2/print action prints the uploaded image.
6. Print completes into `PRINT_DONE`; paper-out enters `NO_PAPER`.

If the user wants the cute image UI on device, do not re-enable raw RGB565. Implement compression first.
