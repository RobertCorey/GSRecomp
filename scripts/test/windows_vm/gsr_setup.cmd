@echo off
rem Run once by Windows' setup, as the system: network driver, ssh by key only, no sleep. windows.py puts it on the disk.
pnputil /add-driver %~dp0NetKVM\*.inf /install > C:\gsr_setup.log 2>&1
xcopy /e /i /y %~dp0OpenSSH-ARM64 "C:\Program Files\OpenSSH" >> C:\gsr_setup.log 2>&1
mkdir C:\ProgramData\ssh
copy /y %~dp0sshd_config C:\ProgramData\ssh\sshd_config >> C:\gsr_setup.log 2>&1
copy /y %~dp0authorized_keys C:\ProgramData\ssh\administrators_authorized_keys >> C:\gsr_setup.log 2>&1
icacls C:\ProgramData\ssh\administrators_authorized_keys /inheritance:r /grant *S-1-5-18:F *S-1-5-32-544:F >> C:\gsr_setup.log 2>&1
mkdir C:\Windows\Setup\Scripts
copy /y %~dp0gsr_first.cmd C:\Windows\Setup\Scripts\SetupComplete.cmd >> C:\gsr_setup.log 2>&1
