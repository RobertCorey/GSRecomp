@echo off
rem Run once by Windows when it is installed.
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Program Files\OpenSSH\install-sshd.ps1" >> C:\gsr_setup.log 2>&1
netsh advfirewall firewall add rule name="ssh for the tests" dir=in action=allow protocol=TCP localport=22 >> C:\gsr_setup.log 2>&1
sc config sshd start= auto >> C:\gsr_setup.log 2>&1
powercfg /change standby-timeout-ac 0
powercfg /hibernate off
reg add HKLM\SYSTEM\CurrentControlSet\Control\FileSystem /v LongPathsEnabled /t REG_DWORD /d 1 /f
net start sshd >> C:\gsr_setup.log 2>&1
