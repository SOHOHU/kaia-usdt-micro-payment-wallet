from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from database.models import Base, MMWhitelist, MMStatus


def init_db(db_path: str = "rfq_demo.db"):
    engine = create_engine(f"sqlite:///{db_path}", echo=False)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal


def seed_whitelist(session):
    mms = [
        MMWhitelist(
            mm_id="MM_ALPHA",
            name="Alpha Liquidity Partners",
            sender_comp_id="MM_ALPHA",
            socket_address="127.0.0.1:9001",
            status=MMStatus.ACTIVE,
            reliability_score=95,
        ),
        MMWhitelist(
            mm_id="MM_BETA",
            name="Beta Market Solutions",
            sender_comp_id="MM_BETA",
            socket_address="127.0.0.1:9002",
            status=MMStatus.ACTIVE,
            reliability_score=90,
        ),
    ]
    for mm in mms:
        session.add(mm)
    session.commit()


def load_market_makers(session) -> list:
    return session.query(MMWhitelist).filter(MMWhitelist.status == MMStatus.ACTIVE).all()
