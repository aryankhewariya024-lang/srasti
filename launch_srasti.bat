@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo SRASTI virtual environment not found at .venv\Scripts\pythonw.exe
    pause
    exit /b 1
)
start "SRASTI" ".venv\Scripts\pythonw.exe" "main.py"
