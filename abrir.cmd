@echo off
rem Abre o Auditor de cookies no navegador. Clique duas vezes neste arquivo.
title Auditor de cookies
cd /d "%~dp0"
".venv\Scripts\python.exe" -m auditor abrir %*
if errorlevel 1 pause
