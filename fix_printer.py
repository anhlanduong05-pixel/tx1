#!/usr/bin/env python3
"""Apply safety fixes to printer_spi.c"""
import os, shutil

filepath = r"D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\sdk\app\printer\printer_spi.c"

with open(filepath, 'rb') as f:
    data = f.read()

lines = data.split(b'\n')
changed = 0

for i in range(len(lines)):
    raw = lines[i]

    # Fix 1 & 2: Replace commented-out gpio_set_val with printer_emergency_stop()
    # in error paths (both no-paper and tm-error)
    if raw.strip() == b'//gpio_set_val(PRINTER_EN_PIN,0);\t\t\t\t\t\t\t//disable printer power' or \
       raw.strip().startswith(b'//gpio_set_val(PRINTER_EN_PIN,0)'):
        lines[i] = raw.replace(
            b'//gpio_set_val(PRINTER_EN_PIN,0);\t\t\t\t\t\t\t//disable printer power',
            b'printer_emergency_stop();'
        )
        if lines[i] == raw:  # didn't match exact, try another pattern
            lines[i] = raw.replace(
                b'//gpio_set_val(PRINTER_EN_PIN,0);',
                b'printer_emergency_stop();'
            )
        print(f"  Line {i+1}: replaced commented gpio with emergency_stop")
        changed += 1

    # Fix 3: Add timeout to pre-heat wait loop
    if b'while(pre_heat_flag == 0)' in raw:
        indent = b'        '
        new_block = [
            indent + b'{',
            indent + b'    uint32_t preheat_wait = 0;',
            raw,  # the while line
            indent + b'    os_sleep_ms(10);',
            indent + b'    preheat_wait += 10;',
            indent + b'    if(preheat_wait >= PREHEAT_TIMEOUT_MS) {',
            indent + b'        os_printf("printer: pre-heat timeout! timer broken?\\r\\n");',
            indent + b'        break;',
            indent + b'    }',
            indent + b'}',
        ]
        # Remove the next two lines (os_sleep_ms and closing brace)
        # and replace with the new block
        lines[i] = b'\n'.join(new_block)
        # Remove the lines after: os_sleep_ms(10); and }
        skip = 0
        for j in range(i+1, min(i+4, len(lines))):
            if b'os_sleep_ms(10)' in lines[j]:
                skip += 1
            elif lines[j].strip() == b'}':
                skip += 1
                break
        if skip > 0:
            lines[i+1:i+1+skip] = [b'__SKIP__'] * skip
        print(f"  Line {i+1}: added pre-heat timeout")
        changed += 1

    # Fix 4: Replace gpio_set_val(PRINTER_EN_PIN,0) after print with emergency_stop
    if b'gpio_set_val(PRINTER_EN_PIN,0)' in raw and b'//disable printer power' in raw and i > 870:
        lines[i] = raw.replace(
            b'gpio_set_val(PRINTER_EN_PIN,0);\t  //disable printer power',
            b'printer_emergency_stop();'
        )
        if lines[i] == raw:
            lines[i] = raw.replace(
                b'gpio_set_val(PRINTER_EN_PIN,0);',
                b'printer_emergency_stop();'
            )
        print(f"  Line {i+1}: replaced post-print gpio with emergency_stop")
        changed += 1

# Remove skip markers
lines = [l for l in lines if l != b'__SKIP__']

new_data = b'\n'.join(lines)

with open(filepath, 'wb') as f:
    f.write(new_data)

print(f"\nApplied {changed} fixes to printer_spi.c")
