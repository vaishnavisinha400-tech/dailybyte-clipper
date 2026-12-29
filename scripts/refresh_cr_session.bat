@echo off
REM One-click Content Rewards session refresh for DailyByte.
REM Double-click this file, log in with OTP, done. See docs\CR_SESSION.md.
cd /d "%~dp0.."
python scripts\refresh_cr_session.py %*
echo.
pause
