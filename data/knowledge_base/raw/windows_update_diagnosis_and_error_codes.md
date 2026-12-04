# Windows Update Failure: Diagnosis and Error Codes

**Category:** Windows Update
**Issue:** Windows Update fails to download or install
**Audience:** IT service desk engineers. Steps marked "IT engineer" need local administrator rights.
**Part 1 of 4.** Repair steps: windows_update_repair_and_cache_reset.md. PowerShell and logs: windows_update_powershell_and_logs.md. Escalation and safety: windows_update_escalation_safety_references.md.

## Windows Update Failure Symptoms

* Windows Update settings show "Updates failed: There were problems installing some updates, but we'll try again later".
* The update install stops at a percentage, restarts, and shows "Undoing changes made to your computer".
* The Windows Update download is stuck between 0% and 99%.
* The same Windows Update error code (for example 0x80070002, 0x80248007, 0x800F081F or 0x80070005) appears in every update cycle.

## Windows Update Troubleshooting Scope

In scope: Windows 10 (21H2, 22H2) and Windows 11 (22H2, 23H2, 24H2) Enterprise and Pro; cumulative updates, servicing stack updates and security updates.

Out of scope: feature upgrades blocked by hardware (TPM 2.0 or CPU generation), third-party patching (for example Adobe or Chrome), and antivirus configuration changes, which belong to the endpoint security team.

## Information to Record for a Windows Update Failure

Before taking action, record in the ticket:

1. OS version and build, from winver (example: Windows 11 23H2, build 22631.3007).
2. The failing KB number, from Update history or Event Viewer (example: KB5034441).
3. The exact Windows Update error code, from Update history or Event ID 20 (example: 0x80070002).
4. Who manages updates: Windows Update for Business (Intune) or WSUS. See the PowerShell runbook, section "Inspect Enterprise Update Policies".
5. Space available on the system drive for update staging.

## Windows Update Prerequisites

* Local administrator rights for service operations, component repair and log collection (IT engineer).
* Outbound HTTPS (TCP 443) to Microsoft Update, or to the internal WSUS or Intune Delivery Optimization endpoints.
* Laptop on AC power or at least 50% battery.
* At least 15 GB available on the system drive for update staging (20 GB recommended). If less is available, first follow the low disk space runbook (low_disk_space.md), then retry the update.
* Do not disable MDM enrollment, change Group Policy objects, or stop endpoint detection and response (EDR) sensors.

## Windows Update Diagnosis Step 1: Check Update Staging Capacity and Pending Restart

1. Check the space available on drive C: in Settings > System > Storage. It should be at least 15 GB for update staging.
2. If it is below 15 GB, follow low_disk_space.md. An IT engineer can also run Disk Cleanup (cleanmgr.exe) from an elevated Command Prompt to remove temporary system cache. Never delete user documents or unapproved folders.
3. Check whether a restart is pending (Windows Update shows "Restart required"). If so, restart the computer and check for updates again.
4. If both checks pass and the update still fails, continue to Diagnosis Step 2.

## Windows Update Diagnosis Step 2: Find the Error Code and Failure Stage

1. Open Update history: Windows 11 Settings > Windows Update > Update history; Windows 10 Settings > Update & Security > Windows Update > View update history.
2. Find the failed KB and copy its error code. Event Viewer also lists it: Applications and Services Logs > Microsoft > Windows > WindowsUpdateClient > Operational, Event ID 20.
3. Decide whether the failure happened during scan, download or installation.

## Windows Update Error Code Decision Guide

* 0x80070070 (ERROR_DISK_FULL): not enough capacity for update staging on C:. Follow low_disk_space.md, then retry.
* 0x80244xxx (network or proxy, for example 0x8024401C or 0x8024402C): check WSUS or CDN reachability and the WinHTTP proxy (PowerShell runbook, connectivity test).
* 0x80248007 or 0x80248014 (Windows Update datastore corruption): go to the cache reset in windows_update_repair_and_cache_reset.md.
* 0x800F081F, 0x800F0906 or 0x800F0988 (component store corruption): go directly to DISM and SFC repair in windows_update_repair_and_cache_reset.md.
* 0x80070005 (access denied) or another generic 0x8007xxxx code: start with the built-in Windows Update troubleshooter in windows_update_repair_and_cache_reset.md.
* Indeterminate or unknown code: start with the built-in troubleshooter.

## Windows Update Repair Order

Work in this order and stop when the update installs: (1) built-in troubleshooter, (2) DISM and SFC repair, (3) controlled reset of the update cache, (4) manual standalone .msu install. If the standalone package also fails, collect logs (windows_update_powershell_and_logs.md) and escalate (windows_update_escalation_safety_references.md).

## Source

Derived from the project's "Runbook: Windows Update Failure Troubleshooting" (Enterprise IT Endpoint Engineering, version 1.0, May 2026); original kept in data/knowledge_base/source_documents/. Error code meanings: Microsoft Learn — Windows Update Error Code Reference: https://learn.microsoft.com/windows/deployment/update/windows-update-error-reference
