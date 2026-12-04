"""Session-scoped order binding for the local driver console only."""
import re


def normalize(value):
    if not isinstance(value, str):
        return None
    m = re.fullmatch(r'D-?(\d{3,8})', value.strip().upper())
    return 'D-' + m.group(1) if m else None


def make_tools(api, selected):
    """Wrap the existing API adapter; no unguarded write tool is returned."""
    locked = normalize(selected) if selected else None
    if selected and not locked:
        raise ValueError('Invalid selected order ID')

    def blocked(reason, **details):
        return {'success': False, 'guard_blocked': True, 'message': reason, **details}

    def check(order_id, write=False):
        actual = normalize(order_id)
        if not actual:
            return blocked('Order ID unclear. Ask for exact digits; never guess.')
        if locked and actual != locked:
            return blocked('Spoken order differs from selected order. Do not substitute either ID; ask driver to verify and restart if needed.', heard_order=actual, selected_order=locked)
        if write and not locked:
            return blocked('Voice-only recognition mode is read-only. End session and enter the verified order ID to enable writes.')
        return None

    def get_order_details(order_id: str) -> dict:
        """Retrieve the exact order ID. Never guess or silently substitute a different order."""
        error = check(order_id)
        return error if error else api.get_order_details(normalize(order_id))

    def validate_delivery(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
        """Validate quantities for the exact order ID without writing."""
        error = check(order_id)
        return error if error else api.validate_delivery(normalize(order_id), delivered_quantity, damaged_quantity, missing_quantity)

    def get_delivery_status(order_id: str) -> dict:
        """Read persisted delivery status for the exact order ID."""
        error = check(order_id)
        return error if error else api.get_delivery_status(normalize(order_id))

    def save_delivery_draft(order_id: str, delivered_quantity: int, damaged_quantity: int, missing_quantity: int) -> dict:
        """Save a draft only for the driver's independently selected order. First obtain exact order ID read-back confirmation."""
        error = check(order_id, write=True)
        return error if error else api.save_delivery_draft(normalize(order_id), delivered_quantity, damaged_quantity, missing_quantity)

    def check_draft(draft_id, version):
        if not locked:
            return blocked('Voice-only recognition mode is read-only.')
        status = api.get_delivery_status(locked)
        draft = status.get('draft') if status.get('success') else None
        if not isinstance(draft, dict) or normalize(draft.get('order_id')) != locked or draft.get('draft_id') != draft_id or type(version) is not int or draft.get('version') != version:
            return blocked('Draft ID or version does not belong to the selected order, or status could not be verified. No write attempted.')
        return None

    def confirm_delivery_draft(draft_id: str, version: int) -> dict:
        """Confirm only after explicit spoken read-back confirmation of the current order and draft version."""
        error = check_draft(draft_id, version)
        return error if error else api.confirm_delivery_draft(draft_id, version)

    def withdraw_delivery_draft(draft_id: str, version: int) -> dict:
        """Withdraw only the current draft belonging to the selected order after cancellation or unclear correction."""
        error = check_draft(draft_id, version)
        return error if error else api.withdraw_delivery_draft(draft_id, version)

    return [get_order_details, validate_delivery, save_delivery_draft, confirm_delivery_draft, get_delivery_status, withdraw_delivery_draft]


GUARD_PROMPT = """
ADDITIONAL ORDER-ID SAFETY RULES (override any earlier conflicting instruction):
- First retrieve the exact spoken ID, never infer a digit from similar orders. If unclear, ask for the digits individually. Use the actual spoken ID as the tool argument, not a guessed or substituted one.
- Before saving a draft, read back the order ID digit by digit and the retrieved customer; obtain a separate explicit identity confirmation. Then collect quantities and follow the original draft read-back and confirmation process.
- A guard_blocked result means no operation was performed. Never silently switch to the selected ID or retry a different order. Tell the driver to verify the order and, if necessary, end the session and select the correct order.
- In this console, writes require an independently entered order ID. With no selection, only lookup and validation are allowed. Do not claim a draft or commit succeeded in read-only mode.
- If a user changes the order ID, stop processing the old order and ask them to end the session and select the correct order. No new writes until the correct order is verified. Continue to enforce quantity confirmation and supervisor approval.
"""
