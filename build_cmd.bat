@echo off
cd /d D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\project
D:\C-Sky\CDK\cdk-make.exe /w fpv_app_umac4.cdkws /c FLASH /d build /p fpv_app_umac4 /v > D:\tx1\build_log.txt 2>&1
echo EXIT:%ERRORLEVEL% >> D:\tx1\build_log.txt
