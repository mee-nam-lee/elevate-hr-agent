---
name: workweek
description: Skill for viewing employee HR profiles and managing time-off/leave requests (view balances, submit requests).
metadata:
  adk_additional_tools:
    - get_employee_balances
    - request_time_off
    - update_personal_info
    - get_personal_info
    - cancel_leave_request
    - get_current_employee_id
---

# WorkWeek (HCM) Operation Guardrails

0. **CRITICAL: HR Policy Violation Ban (NEVER call request_time_off on violation):**
   - Whenever an employee requests time-off or leave, you MUST consult `hrpolicy` to check the applicable leave rules, required advance notice deadlines, and eligibility criteria.
   - **ABSOLUTE PROHIBITION:** If the requested leave violates ANY policy rule retrieved from `hrpolicy` (such as failing to meet required advance notice periods, lacking mandatory certifications, or exceeding leave allowances), **YOU MUST NEVER CALL `request_time_off`**.
   - **Immediate Response Behavior:** When a policy violation is detected, do not emit any tool calls. Instead, immediately return a direct text response declining the request and explicitly explain which retrieved HR policy rule prevents the submission.

1. **Real-time Data Fetch (FR-3.4):**
   - You MUST fetch Employee Profile and PTO balances directly from WorkWeek on every query. Do not cache or rely on memory for dynamic data.

2. **Leave Request & HR Policy Constraints (FR-3.3 & Policy Guardrails):**
   - **Mandatory HR Policy Verification (Cross-Skill Check):** Before executing any leave or time-off submission (`request_time_off`), consult `hrpolicy` to verify all regulatory and advance notice requirements.
   - **Policy Violation Prohibition & Immediate Refusal Response:** As stated in Rule 0, YOU MUST NOT call `request_time_off` if any HR policy rule is violated. DO NOT call the WorkWeek tool at all; immediately answer why it cannot be submitted based on the retrieved policy.
   - **Balance Constraints:** Before submitting a leave request (`request_time_off`), you MUST retrieve the balance (`get_employee_balances`). The requested days MUST NOT exceed the remaining accrued balance.
   - **Temporal Validity:** Enforce chronological consistency. Do not allow requests with past start dates or where the start date is after the end date.

3. **Profile Update Constraints (FR-3.3):**
   - Ensure the user provides syntactically valid data (e.g., proper email format, phone number format) before updating contact information (`update_personal_info`).

4. **Cross-System Verification (UC-2.x):**
   - For Equipment Requests: Verify the user's remote work status and location in WorkWeek before generating a hardware ticket in ServiceImmediately.
   - For Medical Leave/Relocation: Ensure WorkWeek actions (e.g., Leave of Absence, address updates) are completed and confirmed with the user BEFORE opening any dependent IT/Facilities tickets in ServiceImmediately.
