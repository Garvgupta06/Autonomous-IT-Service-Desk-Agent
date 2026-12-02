# Windows Update Failure: Verification, Escalation, Safety and References

**Category:** Windows Update
**Issue:** Confirming a Windows Update fix, escalating failures, and safe rollback
**Audience:** IT service desk engineers.
**Part 4 of 4.** Diagnosis: windows_update_diagnosis_and_error_codes.md. Repair: windows_update_repair_and_cache_reset.md. Logs: windows_update_powershell_and_logs.md.

## Verify the Windows Update Fix

1. Open Settings > Windows Update and select Check for updates. The pending update should download, install and reach "Pending restart" or "You're up to date" with no error.
2. Restart the computer if Windows Update asks for it.
3. Confirm the update is installed in PowerShell: `Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 5`. The previously failing KB should be listed with the current installation date.
4. Open Reliability Monitor (`perfmon /rel` in the Run dialog). The Windows Update entry should show a blue information icon, "Successful Windows Update", not a red critical event.

## When to Escalate a Windows Update Failure

Escalate the ticket to Tier 3 / Endpoint Engineering / Infrastructure when any of these is true:

1. Component store corruption cannot be repaired: `DISM /Online /Cleanup-Image /RestoreHealth` fails with 0x800F081F, or the repair source cannot be reached although the network works.
2. Access denied (0x80070005) continues after the Windows Update cache reset. This points to permission damage, restrictive group policy or a third-party filter driver.
3. Recurring driver rollbacks: a manufacturer driver from Windows Update repeatedly causes a blue screen or rolls back after restart.
4. Fleet-wide failure: three or more company devices report the same error code for the same KB in one deployment ring.
5. The manual .msu install with wusa.exe also fails.

## Windows Update Escalation Package

Attach this evidence to the escalated Windows Update ticket:

1. Device hostname, OS version and full build number (for example 10.0.22631.3007).
2. KB number and error code (for example KB5034441, 0x80248007).
3. WindowsUpdate.log (windows_update_powershell_and_logs.md, Log Collection 1).
4. Recent CBS.log entries around the install time.
5. Output of `netsh winhttp show proxy` and the WSUS policy values (PowerShell 2 and 3).
6. Every repair already attempted (troubleshooter, DISM, SFC, cache reset, .msu install).

## Windows Update Rollback for State-Changing Repairs

* DISM /RestoreHealth replaces damaged component store files. Windows handles rollback; if the system becomes unstable, boot into Windows Recovery (WinRE) and run `DISM /Cleanup-MountPoints`, or use a system restore point.
* SFC /scannow replaces damaged protected system files from %windir%\WinSxS. Changes are logged in CBS.log and backups are managed by Windows Resource Protection.
* Update cache reset (renamed folders): stop wuauserv and cryptsvc, remove the newly created folders, and rename the .old folders back, for example `ren SoftwareDistribution.old SoftwareDistribution`.
* Manual .msu install: uninstall from Settings > Windows Update > Update history > Uninstall updates, then select the KB.

## Windows Update Safety: Prohibited Actions

* Never delete the %windir%\System32\catroot folder. Only catroot2 can be safely rebuilt; deleting catroot damages Windows system catalog files.
* Never delete the SoftwareDistribution or catroot2 folders; rename them instead.
* Never edit the Windows registry to bypass a Windows Update error, and never use registry cleaners.
* Never use unverified third-party "Windows Update repair" scripts or tools.
* Never disable Windows Defender, the firewall or EDR agents to test update downloads.
* Never change permissions on C:\Windows or C:\Program Files with takeown or icacls to bypass update errors.
* Do not disable MDM enrollment or change Group Policy objects.

## Windows Update References

* Microsoft Learn — Windows Update Troubleshooting Guidance: https://learn.microsoft.com/troubleshoot/windows-client/installing-updates-features-roles/troubleshoot-windows-update-issues
* Microsoft Learn — Windows Update Error Code Reference: https://learn.microsoft.com/windows/deployment/update/windows-update-error-reference
* Microsoft Learn — Repair a Windows Image (DISM): https://learn.microsoft.com/windows-hardware/manufacture/desktop/repair-a-windows-image
* Microsoft Support — Using System File Checker in Windows: https://support.microsoft.com/windows/using-system-file-checker-in-windows-365e0031-36b1-6031-f804-8fd86e0ef4ca
* Microsoft Learn — Get-WindowsUpdateLog Cmdlet: https://learn.microsoft.com/powershell/module/windowsupdate/get-windowsupdatelog
* Microsoft Update Catalog: https://www.catalog.update.microsoft.com/

## Source

Derived from the project's "Runbook: Windows Update Failure Troubleshooting" (Enterprise IT Endpoint Engineering, version 1.0, May 2026); original kept in data/knowledge_base/source_documents/.
