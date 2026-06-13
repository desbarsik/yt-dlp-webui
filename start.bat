@echo off
cd /d "%~dp0"
pip install -r requirements.txt --quiet
start http://localhost:8008
python main.py
pause
