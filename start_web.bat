@echo off
title Poems Data Server
echo [INFO] Starting legacy data server at http://127.0.0.1:5002/
echo [INFO] For the new Vue admin UI, run start_admin_vue.bat
.conda\python server.py
pause
