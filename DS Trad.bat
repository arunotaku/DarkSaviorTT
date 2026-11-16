@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem DS Trad graphical interface. If the window does not open, errors are shown here.
where pythonw >nul 2>nul && (start "" pythonw "DS_Trad.pyw" & exit /b)
python "DS_Trad.pyw"
if errorlevel 1 pause
