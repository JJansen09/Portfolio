@echo off
cd /d %~dp0
echo Starting DiRT Rally 2.0 Bridge Server...
echo Keep this window open while using the Setup DB.
echo.
python bridge.py
pause
