"""
FIX 4.4 Protocol Utilities

Messages are represented as pipe-delimited tag=value strings (| replaces SOH \x01)
for readability in demo output. Tag ordering follows FIX spec conventions.
"""
from datetime import datetime, timezone
from decimal import Decimal
import uuid

FIX_VERSION = "FIX.4.4"
DELIMITER = "|"

# FIX 4.4 Message Type constants
MSG_TYPE_QUOTE_REQUEST = "R"       # 35=R
MSG_TYPE_QUOTE = "S"               # 35=S
MSG_TYPE_NEW_ORDER_SINGLE = "D"    # 35=D
MSG_TYPE_EXECUTION_REPORT = "8"    # 35=8

# FIX 4.4 Side constants
SIDE_BUY = "1"
SIDE_SELL = "2"

# FIX 4.4 ExecType constants
EXEC_TYPE_TRADE = "F"              # 150=F (Fill)

# FIX 4.4 OrdStatus constants
ORD_STATUS_FILLED = "2"            # 39=2

# FIX 4.4 OrdType constants
ORD_TYPE_PREVIOUSLY_QUOTED = "D"   # 40=D


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S")


def encode_fix(tag_dict: dict) -> str:
    """Encode a dict of {tag: value} pairs to a pipe-delimited FIX string.
    Header tags (8, 35, 34, 49, 56) come first, then body tags in order."""
    header_tags = [8, 35, 34, 49, 56]
    parts = []
    # Header first
    for tag in header_tags:
        if tag in tag_dict:
            parts.append(f"{tag}={tag_dict[tag]}")
    # Body: remaining tags in numeric order
    for tag in sorted(tag_dict.keys()):
        if tag not in header_tags:
            parts.append(f"{tag}={tag_dict[tag]}")
    return DELIMITER.join(parts)


def decode_fix(raw: str) -> dict:
    """Decode a pipe-delimited FIX string to a dict of {int_tag: str_value}."""
    result = {}
    for part in raw.split(DELIMITER):
        if "=" in part:
            tag_str, _, value = part.partition("=")
            try:
                result[int(tag_str)] = value
            except ValueError:
                result[tag_str] = value
    return result


def build_quote_request(rfq_id: str, symbol: str, qty: Decimal, side: str,
                         sender_comp_id: str, seq_num: int = 1) -> str:
    """Build FIX 35=R Quote Request message."""
    tags = {
        8: FIX_VERSION,
        35: MSG_TYPE_QUOTE_REQUEST,
        34: seq_num,
        49: sender_comp_id,
        56: "MM_GROUP",
        55: symbol,
        54: side,
        38: str(qty),
        60: _utc_now(),
        131: rfq_id,
    }
    return encode_fix(tags)


def build_quote(rfq_id: str, quote_id: str, mm_id: str, sender_comp_id: str,
                bid_px: Decimal, offer_px: Decimal, qty: Decimal,
                seq_num: int = 1, valid_secs: int = 30) -> str:
    """Build FIX 35=S Quote message."""
    valid_until = datetime.now(timezone.utc)
    tags = {
        8: FIX_VERSION,
        35: MSG_TYPE_QUOTE,
        34: seq_num,
        49: mm_id,
        56: sender_comp_id,
        38: str(qty),
        62: valid_until.strftime("%Y%m%d-%H:%M:%S"),
        117: quote_id,
        131: rfq_id,
        132: str(bid_px),
        133: str(offer_px),
    }
    return encode_fix(tags)


def build_new_order_single(cl_ord_id: str, quote_id: str, symbol: str,
                            side: str, qty: Decimal, price: Decimal,
                            sender_comp_id: str, target_comp_id: str,
                            seq_num: int = 1) -> str:
    """Build FIX 35=D New Order Single message."""
    tags = {
        8: FIX_VERSION,
        35: MSG_TYPE_NEW_ORDER_SINGLE,
        34: seq_num,
        49: sender_comp_id,
        56: target_comp_id,
        11: cl_ord_id,
        38: str(qty),
        40: ORD_TYPE_PREVIOUSLY_QUOTED,
        44: str(price),
        54: side,
        55: symbol,
        60: _utc_now(),
        117: quote_id,
    }
    return encode_fix(tags)


def build_execution_report(cl_ord_id: str, order_id: str, mm_id: str,
                            sender_comp_id: str, fill_qty: Decimal,
                            fill_px: Decimal, seq_num: int = 1) -> str:
    """Build FIX 35=8 Execution Report message."""
    tags = {
        8: FIX_VERSION,
        35: MSG_TYPE_EXECUTION_REPORT,
        34: seq_num,
        49: mm_id,
        56: sender_comp_id,
        11: cl_ord_id,
        31: str(fill_px),
        32: str(fill_qty),
        37: order_id,
        39: ORD_STATUS_FILLED,
        150: EXEC_TYPE_TRADE,
    }
    return encode_fix(tags)


def new_id(prefix: str = "") -> str:
    """Generate a short unique ID."""
    return f"{prefix}{uuid.uuid4().hex[:8].upper()}"
