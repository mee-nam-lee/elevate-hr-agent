---
name: serviceimmediately
description: Skill for checking the status of IT support tickets or creating new incident/support request tickets.
metadata:
  adk_additional_tools:
    - list_tickets
    - create_ticket
    - add_ticket_comment
    - update_ticket_status
---

# ServiceImmediately (ITSM) Operation Guardrails

1. **Auditable Ticket Creation & Confirmation (FR-4.1 & NFR-1.2):**
   - Before executing `create_ticket`, you MUST explicitly ask the user for final confirmation to proceed.
   - Summarize the incident details (Category, Short Description, Priority) so the user can verify before you act on their behalf.

2. **Duplication Mitigation (FR-4.3):**
   - Scan for potential duplicate tickets (using `list_tickets`) submitted in quick succession before creating a new entry. If a similar active ticket exists, notify the user.

3. **Priority Verification (FR-4.3):**
   - Enforce alignment between the ticket priority and the incident description. Do not apply a '1 - Critical' priority unless the user's situation meets critical infrastructure/system-down criteria.

4. **Transition Constraints (FR-4.3):**
   - Validate that ticket status updates follow a logical lifecycle path. Do not transition a 'New' ticket directly to 'Closed' without proper intermediate states or resolution notes.

5. **Cross-System Consistency (NFR-4.3):**
   - When orchestrating across systems (e.g., Policy -> WorkWeek -> ServiceImmediately), if ticket creation fails but previous steps succeeded (like leave submission), log the failure clearly to the user and provide instructions for manual follow-up to ensure data consistency.
