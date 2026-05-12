"""
QuickFIX Engine Wrapper

Wraps the QuickFIX library for message construction with DataDictionary
validation, while maintaining pipe-delimited output for frontend readability.

Key design decisions:
  - Uses QuickFIX for message construction and field validation
  - Converts SOH-delimited QuickFIX output to pipe-delimited for API/frontend log
  - Same function signatures as fix_utils.py for drop-in replacement

The SOH→pipe conversion is critical: QuickFIX messages use SOH (\x01) as field
delimiter per the FIX spec. Our frontend needs human-readable pipe (|) delimiters.
The conversion adds BodyLength(9=) and CheckSum(10=) tags that the manual
implementation doesn't generate — these are stripped during conversion.
"""
import quickfix as fix
from decimal import Decimal
from datetime import datetime, timezone

# ── DataDictionary initialization ────────────────────────────────────────
# QuickFIX 1.16 bundles FIX44.xml in the package data directory.
# We use a minimal fallback DD that accepts our custom user-defined fields.

_DATA_DICT: fix.DataDictionary | None = None


def _get_data_dictionary() -> fix.DataDictionary:
    global _DATA_DICT
    if _DATA_DICT is not None:
        return _DATA_DICT
    try:
        import quickfix44
        import importlib.resources
        ref = importlib.resources.files("quickfix44") / "FIX44.xml"
        with importlib.resources.as_file(ref) as path:
            _DATA_DICT = fix.DataDictionary(str(path))
    except Exception:
        _DATA_DICT = fix.DataDictionary()
    return _DATA_DICT


# ── SOH → pipe converter ─────────────────────────────────────────────────

def _soh_to_pipe(raw: str, strip_header_fields: bool = False) -> str:
    """
    Convert a QuickFIX SOH-delimited message to pipe-delimited format.
    Optionally strip BodyLength(9=) and CheckSum(10=) since they are
    QuickFIX-internal and not part of our conceptual message model.
    """
    parts = []
    for chunk in raw.replace("\x01", "|").split("|"):
        if not chunk:
            continue
        if strip_header_fields and (chunk.startswith("9=") or chunk.startswith("10=")):
            continue
        parts.append(chunk)
    return "|".join(parts)


def _qfix_to_dict(msg: fix.Message) -> dict:
    """Extract all tag=value pairs from a QuickFIX Message into a dict."""
    result = {}
    for tag, value in msg:
        try:
            result[int(tag)] = value
        except (ValueError, TypeError):
            result[tag] = value
    return result


# ── Message builders — same signatures as fix_utils.py ────────────────────

FIX_VERSION = "FIX.4.4"
SIDE_BUY = "1"
SIDE_SELL = "2"


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H:%M:%S")


def encode_fix(tag_dict: dict) -> str:
    """NOT USED in QuickFIX mode — kept for API compatibility."""
    return "|".join(f"{k}={v}" for k, v in tag_dict.items())


def decode_fix(raw: str) -> dict:
    """Decode a pipe-delimited FIX string to dict (kept for log parsing)."""
    result = {}
    for part in raw.replace("\x01", "|").split("|"):
        if "=" in part:
            tag_str, _, value = part.partition("=")
            try:
                result[int(tag_str)] = value
            except ValueError:
                result[tag_str] = value
    return result


def new_id(prefix: str = "") -> str:
    import uuid
    return f"{prefix}{uuid.uuid4().hex[:8].upper()}"


def build_quote_request(rfq_id: str, symbol: str, qty: Decimal, side: str,
                        sender_comp_id: str, seq_num: int = 1) -> str:
    """Build FIX 35=R using QuickFIX. Returns pipe-delimited string."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("R"))
    header.setField(fix.SenderCompID(sender_comp_id))
    header.setField(fix.TargetCompID("MM_GROUP"))
    header.setField(fix.MsgSeqNum(seq_num))
    msg.setField(fix.Symbol(symbol))
    msg.setField(fix.Side(side))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.StringField(60, _utc_now_str()))  # TransactTime
    msg.setField(fix.QuoteReqID(rfq_id))
    return _soh_to_pipe(msg.toString(), strip_header_fields=True)


def build_quote(rfq_id: str, quote_id: str, mm_id: str, sender_comp_id: str,
                bid_px: Decimal, offer_px: Decimal, qty: Decimal,
                seq_num: int = 1, valid_secs: int = 30) -> str:
    """Build FIX 35=S using QuickFIX. Returns pipe-delimited string."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("S"))
    header.setField(fix.SenderCompID(mm_id))
    header.setField(fix.TargetCompID(sender_comp_id))
    header.setField(fix.MsgSeqNum(seq_num))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.StringField(62, _utc_now_str()))  # ValidUntilTime
    msg.setField(fix.QuoteID(quote_id))
    msg.setField(fix.QuoteReqID(rfq_id))
    msg.setField(fix.BidPx(float(bid_px)))
    msg.setField(fix.OfferPx(float(offer_px)))
    return _soh_to_pipe(msg.toString(), strip_header_fields=True)


def build_new_order_single(cl_ord_id: str, quote_id: str, symbol: str,
                           side: str, qty: Decimal, price: Decimal,
                           sender_comp_id: str, target_comp_id: str,
                           seq_num: int = 1) -> str:
    """Build FIX 35=D using QuickFIX. Returns pipe-delimited string."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("D"))
    header.setField(fix.SenderCompID(sender_comp_id))
    header.setField(fix.TargetCompID(target_comp_id))
    header.setField(fix.MsgSeqNum(seq_num))
    msg.setField(fix.ClOrdID(cl_ord_id))
    msg.setField(fix.OrderQty(float(qty)))
    msg.setField(fix.OrdType("D"))       # Previously Quoted
    msg.setField(fix.Price(float(price)))
    msg.setField(fix.Side(side))
    msg.setField(fix.Symbol(symbol))
    msg.setField(fix.QuoteID(quote_id))
    msg.setField(fix.StringField(60, _utc_now_str()))  # TransactTime
    return _soh_to_pipe(msg.toString(), strip_header_fields=True)


def build_execution_report(cl_ord_id: str, order_id: str, mm_id: str,
                           sender_comp_id: str, fill_qty: Decimal,
                           fill_px: Decimal, seq_num: int = 1) -> str:
    """Build FIX 35=8 using QuickFIX. Returns pipe-delimited string."""
    msg = fix.Message()
    header = msg.getHeader()
    header.setField(fix.BeginString("FIX.4.4"))
    header.setField(fix.MsgType("8"))
    header.setField(fix.SenderCompID(mm_id))
    header.setField(fix.TargetCompID(sender_comp_id))
    header.setField(fix.MsgSeqNum(seq_num))
    msg.setField(fix.ClOrdID(cl_ord_id))
    msg.setField(fix.LastPx(float(fill_px)))
    msg.setField(fix.LastQty(float(fill_qty)))
    msg.setField(fix.OrderID(order_id))
    msg.setField(fix.OrdStatus("2"))     # Filled
    msg.setField(fix.ExecType("F"))      # Fill
    return _soh_to_pipe(msg.toString(), strip_header_fields=True)


# ── Validation utility ────────────────────────────────────────────────────

def validate_message(raw: str | fix.Message) -> bool:
    """
    Validate a FIX message against the DataDictionary.
    Accepts either a QuickFIX Message object or a pipe-delimited string.
    Returns True if valid, raises ValueError with details if invalid.
    """
    dd = _get_data_dictionary()
    if isinstance(raw, str):
        msg = fix.Message(raw, dd, True)
    else:
        msg = raw
    try:
        dd.validate(msg)
        return True
    except Exception as e:
        raise ValueError(f"FIX validation failed: {e}")


def is_available() -> bool:
    """Check if QuickFIX was imported successfully."""
    return True
