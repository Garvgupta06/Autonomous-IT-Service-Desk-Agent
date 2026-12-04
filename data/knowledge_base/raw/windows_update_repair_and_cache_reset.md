# Windows Update Failure: Repair and Cache Reset

**Category:** Windows Update
**Issue:** Repairing a failed Windows Update install
**Audience:** IT service desk engineers. All commands need an elevated (Run as Administrator) Command Prompt or PowerShell.
**Part 2 of 4.** Start with windows_update_diagnosis_and_error_codes.md to find the error code. Use the repairs below in order and stop when the update installs.

## Windows Update Repair 1: Built-in Windows Update Troubleshooter

Purpose: automated basic repair of Windows Update service settings and queues.

1. Windows 11: Settings > System > Troubleshoot > Other troubleshooters > Windows Update > Run.
2. Windows 10: Settings > Update & Security > Troubleshoot > Additional troubleshooters > Windows Update > Run the troubleshooter.
3. Expected result: "Check for Windows Update issues — Fixed" or "No changes were made".
4. If issues were fixed, open Settings > Windows Update and select Check for updates.
5. If nothing was found, or the update still fails, go to Windows Update Repair 2 (DISM and SFC).

## Windows Update Repair 2: DISM and SFC Component Store Repair

Purpose: find and repair corruption in the Windows component store (%windir%\WinSxS) and damaged Windows system files. Use first for error 0x800F081F, 0x800F0906 or 0x800F0988.

1. Read-only check of the component store: `DISM /Online /Cleanup-Image /ScanHealth`
2. If corruption is reported, repair it: `DISM /Online /Cleanup-Image /RestoreHealth`
3. Repair Windows system files: `sfc /scannow`
4. Expected DISM result: "The restore operation completed successfully". Expected SFC result: "found corrupt files and successfully repaired them" or "did not find any integrity violations".
5. If DISM succeeds, restart the computer and retry Windows Update.
6. If DISM fails with 0x800F081F (source files could not be found), the proxy or WSUS is probably blocking the repair files. Do not use registry cleaners; collect logs and escalate.
7. If the image is clean but Windows Update still fails, go to Windows Update Repair 3.

Logs for DISM and SFC: %windir%\Logs\CBS\CBS.log and %windir%\Logs\DISM\dism.log.

## Windows Update Repair 3: Controlled Reset of the Windows Update Cache

Purpose: clear cached update downloads and rebuild the local update database. Use first for datastore errors 0x80248007 or 0x80248014.

Safety: never delete these folders. Rename them to .old so the change can be rolled back.

1. Open an elevated Command Prompt.
2. Stop the update services: `net stop wuauserv`, `net stop cryptSvc`, `net stop bits`, `net stop msiserver`
3. Rename the cache folders: `ren C:\Windows\SoftwareDistribution SoftwareDistribution.old` and `ren C:\Windows\System32\catroot2 catroot2.old`
4. Start the services again: `net start msiserver`, `net start bits`, `net start cryptSvc`, `net start wuauserv`
5. If a folder is locked, make sure all four services are fully stopped, then retry the rename.
6. Open Settings > Windows Update and check for updates. Allow up to 10 minutes for the new cache to build.
7. If the update installs, verify the fix (escalation runbook, "Verify the Windows Update Fix"). If it fails with the same error, go to Windows Update Repair 4.

## Windows Update Repair 4: Manual Standalone Package (.msu) Install

Purpose: find out whether the fault is in the Windows Update client or in the update package itself.

1. Note the failing KB number (for example KB5034441).
2. In an approved browser, open the official Microsoft Update Catalog: https://www.catalog.update.microsoft.com/
3. Search for the KB number and pick the entry matching the OS version (for example Windows 11 23H2) and architecture (x64 or ARM64).
4. Download the .msu file.
5. Install it from an elevated Command Prompt: `wusa.exe "C:\Path\To\UpdatePackage.msu" /quiet /norestart`
6. Check Event Viewer > Windows Logs > Setup for Event ID 2 (installed successfully), then restart.
7. If wusa.exe fails, stop further repair, collect logs (windows_update_powershell_and_logs.md) and escalate.

## Source

Derived from the project's "Runbook: Windows Update Failure Troubleshooting" (Enterprise IT Endpoint Engineering, version 1.0, May 2026); original kept in data/knowledge_base/source_documents/. References: Microsoft Learn — Repair a Windows Image (DISM): https://learn.microsoft.com/windows-hardware/manufacture/desktop/repair-a-windows-image ; Microsoft Support — Using System File Checker in Windows: https://support.microsoft.com/windows/using-system-file-checker-in-windows-365e0031-36b1-6031-f804-8fd86e0ef4ca
