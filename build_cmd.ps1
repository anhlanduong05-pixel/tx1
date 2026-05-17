Set-Location "D:\tx1\sdk\TXW81x_FPV-v2.5.4.7-41396\TXW81x_FPV-v2.5.4.7-41396\project"
& "D:\C-Sky\CDK\cdk-make.exe" /w "fpv_app_umac4.cdkws" /c FLASH /d build /p fpv_app_umac4 /v 2>&1 | Out-File -FilePath "D:\tx1\build_log.txt" -Encoding UTF8
Write-Output "EXIT:$LASTEXITCODE" | Out-File -FilePath "D:\tx1\build_log.txt" -Append -Encoding UTF8
