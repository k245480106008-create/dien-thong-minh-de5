@echo off
title Dien Thong Minh IoT - Desktop App
cd /d "%~dp0"
start /b node server/index.js
timeout /t 2 /nobreak >nul
where msedge >nul 2>&1
if %errorlevel%==0 (
  start msedge --app=http://localhost:3000
) else (
  start http://localhost:3000
)
