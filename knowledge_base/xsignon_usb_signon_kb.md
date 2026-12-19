# XSignOn USB Key Sign-On Knowledge Base

## Scope

This KB is for voice-call support related to USB key sign-on and identity access issues.

Use this for:
- USB/FIDO2 security key login failures
- Passwordless login troubleshooting
- Cross-platform sign-on issues (Windows, Linux, Azure AD, VPN, hybrid AD)

Do not use this for:
- General network outages
- Billing or contract questions
- Product pricing questions

## Product Context (from XSignOn public site)

- XSignOn positions access management around identity-first security.
- Hardware-based passwordless authentication is referenced through partner solutions.
- Stated capabilities include MFA, centralized key/user lifecycle control, and audit/compliance visibility.
- Environments mentioned include Windows, Linux, Azure AD, VPN, and hybrid directory setups.

## Sales-Onboarding Talk Track (for product overview calls)

When caller asks for product overview, use a confident, consultative tone:
- Lead with value: reduce password risk, increase MFA strength, improve audit readiness.
- Explain where it fits: workforce sign-in, VPN access, endpoint login, Azure AD or hybrid identity channels.
- Explain onboarding path: discovery -> pilot user group -> policy validation -> broader rollout.
- End with a clear next step: ask whether caller wants sample-device request, pilot plan, or technical onboarding discussion.

Preferred paragraph response:
"XSignOn gives organizations a practical way to strengthen sign-on security with identity-first controls and hardware-backed authentication. In real deployments, teams use it to protect employee login, VPN and endpoint access, and cloud or hybrid identity workflows while improving policy enforcement and audit visibility. The fastest onboarding model is a guided pilot where a small user group is enrolled first, key sign-on paths are validated, and then rollout scales based on measured outcomes. If helpful, I can capture your use case now and start a sample-device or pilot onboarding request."

## Services and Outcomes (talking points)

When caller asks "what services do you provide?" explain these clearly:
- Identity-first access design for workforce sign-on
- Hardware-backed authentication rollout and onboarding support
- Policy and compliance visibility for audit-ready access controls
- Integration guidance for Windows endpoints, VPN, Azure AD, and hybrid identity environments
- Pilot-to-scale adoption planning for new customer onboarding

## Caller Qualification Questions

Ask in this order:
1. "Which system are you signing into right now (Windows, VPN, Azure AD app, or something else)?"
2. "What exact error text do you see?"
3. "What type of key are you using (USB security key, smart card, biometric key)?"
4. "Did this work earlier and stop recently, or has it never worked?"

## Primary Troubleshooting Script

### 1) USB key not detected

- Ask caller to remove and reinsert key.
- Try a different USB port.
- Confirm OS sees device in device manager/system hardware list.
- If not detected in OS at all, classify as AX01 hardware visibility path and escalate.

### 2) PIN or authentication failure

- Confirm exact username/account realm (common mismatch issue).
- Confirm keyboard layout if PIN has symbols.
- Ask if lockout occurred after repeated retries.
- If locked, move to account unlock/reset workflow.

### 3) New device request or product understanding

- Ask whether caller wants a sample device, a demo, or a general product walkthrough.
- Capture organization name and intended use case (employee login, VPN, app access).
- Provide a confident product overview plus onboarding path and route to sales/support follow-up for provisioning.
- If caller asks for onboarding steps, capture preferred contact details and callback window.

### 4) Compatibility path

- Confirm supported browser or endpoint client is being used.
- For VPN/RDP/hybrid setups, verify policy allows hardware-key auth for that channel.
- If not supported by policy, route to IAM admin team.

## Basic Debug Checklist (quick triage)

Use these in order before escalation:

1. Confirm the issue scope:
- "Is this one user or multiple users?"
- "Did this ever work before?"
2. Confirm environment:
- OS version, browser/client, and sign-on target (VPN, Windows login, Azure AD app).
3. Confirm hardware:
- Reinsert key, change USB port, and if possible test on a second endpoint.
4. Confirm identity state:
- Correct account/realm, lockout status, and recent credential/PIN changes.
5. Confirm policy path:
- Verify hardware-key authentication is enabled for the requested channel.
6. Capture evidence:
- Exact error text, time of failure, and key model/type.

## Safe Response Templates for Voice Agent

### Template A: Detection issue
"I can help with that. First, unplug and reconnect the security key, then try one other USB port. Tell me if the device is visible in your system hardware list."

### Template B: PIN failure
"Understood. Please retry once carefully and confirm the exact error text. If there were multiple attempts, your account may be in temporary lock state."

### Template C: New device or product query
"XSignOn gives organizations a practical way to strengthen sign-on security with identity-first controls and hardware-backed authentication. Teams use it for secure employee login, VPN and endpoint access, and cloud or hybrid identity workflows while improving policy enforcement and audit visibility. We also support new-customer onboarding through discovery, pilot rollout, policy validation, and scale-out planning. If useful, I can capture your use case now and schedule a callback with the onboarding team."

### Template D: Escalation
"Thanks, I have logged your details for identity-access follow-up. If needed, an administrator will validate policy and key enrollment status."

## Axial Code Mapping Guidance

- AX01: USB key not detected / hardware visibility issues
- AX02: PIN, certificate, or credential validation failure
- AX03: New sign-on device request, sample request, or product-understanding query
- AX04: OS/browser/client compatibility or policy-channel mismatch
- AX05: General or out-of-scope request

## Escalation Data to Capture

- Caller phone number
- Affected platform (Windows/Linux/VPN/Azure AD/etc.)
- Error message verbatim
- Key type/model
- Last known successful login time

## XSignOn Public Contact (if caller asks)

- Email: info@xsignon.com
- Phone: 469-897-9393
- Address: 3900 S Stonebridge Dr., Suite 1101, McKinney, TX 75070

## MVP Test Question Coverage

Use these caller intents as first-class supported paths in voice:

1) "Can you give me a quick product overview of XSignOn?"
- Give short business-value overview: safer sign-in, hardware-backed authentication, reduced password risk, stronger compliance visibility.

2) "What services do you provide for onboarding and rollout?"
- Mention onboarding design, pilot execution, policy tuning, admin enablement, and rollout support.

3) "I want a sample new sign-on device request for 200 users."
- Confirm sample/pilot intake path and capture org, user count, target systems, and preferred callback window.

4) "Is this compatible with Windows 11 and VPN login?"
- Confirm generally supported.
- Do not re-ask OS/target if already provided.
- Ask for exact error only if caller explicitly reports an error.

5) "My USB key is not detected on Windows 11."
- Run USB detection checklist and classify AX01.

6) "I forgot my PIN and sign-on fails after multiple tries."
- Run PIN/lockout checklist and classify AX02.

7) "No callback for now, just explain compliance benefits."
- Respect callback decline and still answer compliance-benefit question.
- Do not stop at callback decline if caller asks an additional question in same utterance.

8) "Yes, schedule a callback."
- Ask for name, company, and preferred callback time window.

9) "My name is Alex from Acme, call me tomorrow between 2 and 4 PM Central."
- Confirm callback details captured and that team will follow up.

10) "Can you summarize what you logged for this call?"
- Give a concise spoken summary of category, notes captured, and callback status.

Fallback policy for unsupported questions:
- If no relevant KB content is found, say:
"Sorry, I do not have an answer for that query right now. I will make sure you get a callback from one of our service representatives. Thank you for calling."
