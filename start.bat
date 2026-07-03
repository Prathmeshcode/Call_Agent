@echo off
title AI Call Agent Service
cd /d "%~dp0"

echo ===================================================
echo 📞 AI Call Agent Service Manager
echo ===================================================

:: 1. Check Python availability
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found in your PATH. Please install Python.
    pause
    exit /b 1
)

:: 2. Detect, bootstrap, or activate virtual environment
if exist ".venv\Scripts\activate.bat" (
    echo [INFO] Activating existing virtual environment venv...
    call .venv\Scripts\activate.bat
) else (
    if exist "requirements.txt" (
        echo [INFO] Virtual environment venv not found. Bootstrapping a new one...
        python -m venv .venv
        if %errorlevel% neq 0 (
            echo [ERROR] Failed to create virtual environment.
            pause
            exit /b 1
        )
        echo [INFO] Activating new virtual environment...
        call .venv\Scripts\activate.bat
        echo [INFO] Installing dependencies from requirements.txt...
        pip install -r requirements.txt
        if %errorlevel% neq 0 (
            echo [ERROR] Failed to install dependencies.
            pause
            exit /b 1
        )
        echo [INFO] Virtual environment successfully bootstrapped!
    ) else if exist "..\.venv\Scripts\activate.bat" (
        echo [INFO] Activating parent virtual environment parent-venv...
        call ..\.venv\Scripts\activate.bat
    ) else (
        echo [WARNING] No virtual environment found and requirements.txt missing. Using system-wide Python.
    )
)

:: 3. Run the service in an auto-restart loop for high availability
:run
echo [INFO] Starting main_live.py on port 5050...
echo [INFO] Press Ctrl+C to terminate the service.
echo.

python main_live.py

echo.
echo [WARNING] Service terminated or crashed with Exit Code %errorlevel%.
echo [INFO] Restarting in 5 seconds...
echo ===================================================
timeout /t 5
goto run
