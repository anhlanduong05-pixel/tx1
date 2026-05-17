#!/usr/bin/env python3
"""Fix pre-heat timeout block formatting"""

filepath = r"D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\sdk\app\printer\printer_spi.c"

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# Fix the pre-heat block: replace with properly formatted version
old_block = """        {
            uint32_t preheat_wait = 0;
        while(pre_heat_flag == 0) {
            os_sleep_ms(10);
            preheat_wait += 10;
            if(preheat_wait >= PREHEAT_TIMEOUT_MS) {
                os_printf("printer: pre-heat timeout! timer broken?\\r\\n");
                break;
            }
        }
\t
\t\tprinter_moto_enable(1);"""

new_block = """        {
            uint32_t preheat_wait = 0;
            while(pre_heat_flag == 0) {
                os_sleep_ms(10);
                preheat_wait += 10;
                if(preheat_wait >= PREHEAT_TIMEOUT_MS) {
                    os_printf("printer: pre-heat timeout! timer broken?\\r\\n");
                    printer_emergency_stop();
                    break;
                }
            }
        }

\t\tprinter_moto_enable(1);"""

if old_block in content:
    content = content.replace(old_block, new_block, 1)
    print("Fixed pre-heat block with proper formatting + emergency stop on timeout")
else:
    print("Block not found, trying line-by-line approach")
    lines = content.split('\n')
    for i, line in enumerate(lines):
        if 'while(pre_heat_flag == 0)' in line:
            # Replace from line i-2 to i+9
            new_lines = [
                '        {',
                '            uint32_t preheat_wait = 0;',
                '            while(pre_heat_flag == 0) {',
                '                os_sleep_ms(10);',
                '                preheat_wait += 10;',
                '                if(preheat_wait >= PREHEAT_TIMEOUT_MS) {',
                '                    os_printf("printer: pre-heat timeout! timer broken?\\r\\n");',
                '                    printer_emergency_stop();',
                '                    break;',
                '                }',
                '            }',
                '        }',
                '',
                '\t\tprinter_moto_enable(1);',
            ]
            # Find where to start replacing (2 lines before the while)
            start = i - 2
            # Find where to end (after the old while block + moto_enable)
            end = i + 1
            for j in range(i+1, min(i+15, len(lines))):
                if 'printer_moto_enable(1)' in lines[j]:
                    end = j + 1
                    break
            print(f"Replacing lines {start+1} to {end}")
            lines[start:end] = new_lines
            content = '\n'.join(lines)
            print("Fixed with line-by-line approach")
            break

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)
