# Windows Update Failure: PowerShell Diagnostics and Log Collection

**Category:** Windows Update
**Issue:** Inspecting Windows Update with PowerShell and collecting logs for escalation
**Audience:** IT service desk engineers. Run every command in an elevated Windows PowerShell or PowerShell 7 session (Run as Administrator).
**Part 3 of 4.** Diagnosis: windows_update_diagnosis_and_error_codes.md. Repair: windows_update_repair_and_cache_reset.md. Escalation: windows_update_escalation_safety_references.md.

## Windows Update PowerShell 1: Inspect Update Service States (inspect only)

Checks that the Windows Update services exist and have the expected startup type. No changes are made.

```
Get-Service -Name wuauserv, bits, cryptsvc, trustedinstaller |
    Select-Object Name, DisplayName, Status, StartType | Format-Table -AutoSize
```

Expected: wuauserv (Windows Update) and bits are Manual or Automatic; cryptsvc (Cryptographic Services) is Automatic; trustedinstaller (Windows Modules Installer) is Manual.

If any of these four services has StartType Disabled, Windows Update cannot work. If cryptsvc is stopped, signature checks on downloaded updates fail with 0x800B0109 or 0x80070005.

## Windows Update PowerShell 2: Inspect Enterprise Update Policies and WSUS (inspect only)

Shows whether the device uses an internal WSUS server or Intune / Windows Update for Business. This only reads policy values; do not edit them.

```
Get-ItemProperty -Path "HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate" -ErrorAction SilentlyContinue |
    Select-Object WUServer, WUStatusServer, TargetReleaseVersion, TargetReleaseVersionInfo | Format-List
```

Expected: on cloud-managed Intune devices the values are empty or minimal. On WSUS devices, WUServer and WUStatusServer point to an internal server (for example https://wsus.corp.contoso.com:8531).

If WUServer is set, test the connection to it (PowerShell 3). A remote device that is off VPN and points to an unreachable WSUS server will time out with 0x8024401C or 0x8024402C.

## Windows Update PowerShell 3: Test Connectivity to Update Servers (inspect only)

```
Test-NetConnection -ComputerName "slscr.update.microsoft.com" -Port 443 |
    Select-Object ComputerName, RemoteAddress, TcpTestSucceeded
netsh winhttp show proxy
```

Expected: TcpTestSucceeded is True, and the WinHTTP proxy matches the company proxy or shows direct access.

If TcpTestSucceeded is False, update downloads are being blocked by a network boundary, proxy or firewall. Escalate to network support with this output.

## Windows Update PowerShell 4: List Recent Update Failure Events (inspect only)

Lists the last five Windows Update installation failures with their error codes.

```
Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-WindowsUpdateClient/Operational'; Id = 20 } -MaxEvents 5 -ErrorAction SilentlyContinue |
    Select-Object TimeCreated, Id, Message | Format-List
```

Expected: events such as "Installation Failure: Windows failed to install the following update with error 0x80070002". Use them to see whether one update or several are failing.

## Windows Update PowerShell 5: Start a Windows Update Scan (changes state)

Asks the Windows Update agent to contact its update source now and list missing updates.

```
$UpdateSession = New-Object -ComObject Microsoft.Update.Session
$UpdateSearcher = $UpdateSession.CreateUpdateSearcher()
$SearchResult = $UpdateSearcher.Search("IsInstalled=0 and Type='Software'")
[PSCustomObject]@{ TotalUpdatesFound = $SearchResult.Updates.Count; Updates = ($SearchResult.Updates | Select-Object -ExpandProperty Title) }
```

If the search fails with a COM HRESULT (for example 0x80240438), the failure is in the scan handshake: check network, certificates and endpoint access policy.

## Windows Update Log Collection 1: Create WindowsUpdate.log

Windows 10 and 11 record Windows Update activity with Event Tracing for Windows, so the log must be decoded:

1. Open PowerShell as Administrator.
2. Run: `Get-WindowsUpdateLog -LogPath "$env:USERPROFILE\Desktop\WindowsUpdate.log"`
3. The file is saved to the current user's Desktop as WindowsUpdate.log.
4. Look for lines starting with FATAL: or WARNING: that contain error codes (for example 8024xxxx).

## Windows Update Log Collection 2: Copy CBS and DISM Logs

The CBS log records update package installs and servicing stack activity.

* CBS log: C:\Windows\Logs\CBS\CBS.log (older logs: C:\Windows\Logs\CBS\CbsPersist_*.cab)
* DISM log: C:\Windows\Logs\DISM\dism.log

Copy them to an escalation folder:

```
$LogDir = "C:\Support\Logs"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
Copy-Item -Path "$env:windir\Logs\CBS\CBS.log" -Destination $LogDir -Force
Copy-Item -Path "$env:windir\Logs\DISM\dism.log" -Destination $LogDir -Force
```

## Windows Update Log Collection 3: Feature Update Setup and Rollback Logs

Only if the failure happened during a feature update or OS build upgrade:

* $env:SystemDrive\$Windows.~BT\Sources\Panther\setupact.log
* $env:SystemDrive\$Windows.~BT\Sources\Panther\setuperr.log

Attach these logs to the escalation ticket (see windows_update_escalation_safety_references.md).

## Source

Derived from the project's "Runbook: Windows Update Failure Troubleshooting" (Enterprise IT Endpoint Engineering, version 1.0, May 2026); original kept in data/knowledge_base/source_documents/. Reference: Microsoft Learn — Get-WindowsUpdateLog Cmdlet: https://learn.microsoft.com/powershell/module/windowsupdate/get-windowsupdatelog
