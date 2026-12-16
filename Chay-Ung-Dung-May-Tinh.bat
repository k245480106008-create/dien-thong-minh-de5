@echo off
title Dien Thong Minh IoT - Python Server
cd /d "%~dp0"
start /b python -m uvicorn server.main:app --host 0.0.0.0 --port 3000
timeout /t 2 /nobreak >nul
where msedge >nul 2>&1
if %errorlevel%==0 (
  start msedge --app=http://localhost:3000
) else (
  start http://localhost:3000
)
