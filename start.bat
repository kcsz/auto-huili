@echo off
title Auto Huili Legacy Collector
echo [INFO] Starting legacy manual data collection...
.conda\python main.py --legacy-collect
echo [DONE] Legacy collection task finished.
pause
