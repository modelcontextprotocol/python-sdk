---
name: refunds
description: Handle a refund. Use when a customer wants to return a book.
---

1. Ask for the order number and the reason for the return.
2. Call `get_order`, and check the order against `references/policy.md`.
3. If it qualifies, confirm the amount with the customer, then call `request_refund`.
4. If it doesn't, tell the customer which rule applies.
