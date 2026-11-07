from datetime import timedelta
from decimal import Decimal as D
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from app.db.models.research_replay import ResearchReplayPlan
from app.domains.research_v2.contracts import TIMEFRAME_ORDER,MarketTimeframe
from app.domains.research_v2.orchestrator import ResearchOrchestrationRequest,build_canonical_research_report
from app.domains.research_v2.strategy_registry import StrategyPricePlan,StrategyDirection
from app.domains.research_v2.setup_htf_sweep_pullback import TradeSetupState
from app.services.research_replay_store import observe_replays,load_replays
from tests.research_v2.helpers import snapshot


def fixture():
    s=snapshot({tf:[100+i*.01 for i in range(90)] for tf in TIMEFRAME_ORDER})
    r=build_canonical_research_report(ResearchOrchestrationRequest(snapshot=s))
    lane=r.strategy_registry.lanes[1]
    c=lane.candidates[0].model_copy(update={'entry_ready':True,'state':TradeSetupState.ENTRY_READY,
        'direction':StrategyDirection.LONG,'plan':StrategyPricePlan(entry_price=D(100),structural_invalidation_price=D(96),buffered_stop_price=D(95),target_price=D(120),risk_per_share=D(5),reward_to_risk=D(4))})
    lane=lane.model_copy(update={'candidates':(c,*lane.candidates[1:]),'preferred_candidate_id':c.candidate_id,'ready_count':1,'conflict':False})
    r=r.model_copy(update={'strategy_registry':r.strategy_registry.model_copy(update={'lanes':(r.strategy_registry.lanes[0],lane,r.strategy_registry.lanes[2])})})
    return s,r


def database():
    engine=create_engine('sqlite://',execution_options={'schema_translate_map':{'india':None}})
    ResearchReplayPlan.__table__.create(engine)
    return engine


def later(s,hi=122):
    f=s.timeframes[3];anchor=f.confirmed_candles[-1]
    # The helper's last candle is an hour before snapshot.as_of. Entry must
    # start at observation time, not the already elapsed missing/partial bar.
    b=anchor.model_copy(update={'candle_id':'next-after-observation','start_at':s.as_of,'end_at':s.as_of+timedelta(hours=1),
        'observed_at':s.as_of+timedelta(hours=1),'open':D(101),'close':D(101),'high':D(hi),'low':D(100)})
    elapsed=anchor.model_copy(update={'candle_id':'elapsed-before-observation','start_at':anchor.end_at,'end_at':s.as_of,'observed_at':s.as_of})
    f=f.model_copy(update={'confirmed_candles':(*f.confirmed_candles,elapsed,b),'confirmed_through':b.end_at})
    return s.model_copy(update={'as_of':b.end_at,'timeframes':(*s.timeframes[:3],f,s.timeframes[4])})


def no_new_candidates(r):
    return r.model_copy(update={'strategy_registry':r.strategy_registry.model_copy(update={'lanes':tuple(l.model_copy(update={'preferred_candidate_id':None}) for l in r.strategy_registry.lanes)})})


def test_persistent_release_is_idempotent_and_survives_candidate_disappearing():
    engine=database();s,r=fixture()
    with Session(engine) as db:
        one=observe_replays(db,r,s,observed_at=s.as_of)
        two=observe_replays(db,r,s,observed_at=s.as_of+timedelta(minutes=1))
        assert len(one.plans)==len(two.plans)==1
        assert one.plans[0].release==two.plans[0].release
        assert two.plans[0].result.state.value=='WAITING_FOR_NEXT_BAR'
    # A fresh DB session represents a process/browser restart.
    with Session(engine) as db:
        result=observe_replays(db,no_new_candidates(r),later(s),observed_at=s.as_of+timedelta(hours=1))
        assert result.plans[0].release==one.plans[0].release
        assert result.plans[0].result.entry_price==D(101)
        assert result.plans[0].result.state.value=='TARGET_REACHED'
        assert result.plans[0].result.net_per_share is None
        assert load_replays(db,s.instrument.trading_symbol)==result


def test_revised_saved_ohlc_fails_closed_without_mutating_original_plan():
    engine=database();s,r=fixture()
    with Session(engine) as db:
        old=observe_replays(db,r,s,observed_at=s.as_of).plans[0]
        frame=s.timeframes[3];bars=list(frame.confirmed_candles)
        bars[-1]=bars[-1].model_copy(update={'high':bars[-1].high+D(1)})
        s=s.model_copy(update={'timeframes':(*s.timeframes[:3],frame.model_copy(update={'confirmed_candles':tuple(bars)}),s.timeframes[4])})
        result=observe_replays(db,no_new_candidates(r),s,observed_at=s.as_of).plans[0]
        assert result.result.state.value=='INVALID_HISTORY'
        assert result.release==old.release
        row=db.scalars(select(ResearchReplayPlan)).one()
        assert row.candles[0]['high']!=str(bars[-1].high)


def test_conflicting_lane_does_not_save_a_trade_plan():
    engine=database();s,r=fixture()
    lanes=list(r.strategy_registry.lanes);lanes[1]=lanes[1].model_copy(update={'conflict':True})
    r=r.model_copy(update={'strategy_registry':r.strategy_registry.model_copy(update={'lanes':tuple(lanes)})})
    with Session(engine) as db:
        assert not observe_replays(db,r,s,observed_at=s.as_of).plans
