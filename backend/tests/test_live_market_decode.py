from datetime import datetime,timezone
from google.protobuf.json_format import MessageToDict
from upstox_client.feeder.proto import MarketDataFeedV3_pb2 as pb
from app.services.live_market_decode import decode_market_frame
from app.services.live_quote_bus import normalise_feed

NOW=int(datetime(2026,10,28,7,tzinfo=timezone.utc).timestamp()*1000)


def frame():
    value=pb.FeedResponse(currentTs=NOW)
    for i in range(6):
        f=value.feeds[str(i)]
        if i==0:body=f.ltpc
        elif i==1:body=f.fullFeed.indexFF.ltpc
        else:
            m=f.fullFeed.marketFF;m.vtt=1234;m.oi=321;m.atp=101
            body=m.ltpc
            for k in range(5):m.marketLevel.bidAskQuote.add(bidQ=100,bidP=101,askQ=101,askP=102)
            m.optionGreeks.delta=.3
            m.marketOHLC.ohlc.add(interval='1d',open=100,high=105,low=98,close=102,vol=1000,ts=NOW)
            m.marketOHLC.ohlc.add(interval='I1',open=100,high=103,low=99,close=102,vol=10,ts=NOW-60000)
        body.ltp=102;body.cp=100;body.ltt=NOW
    return value


def test_selected_protobuf_decode_preserves_quotes_and_bars_without_depth():
    value=frame();old=MessageToDict(value);new=decode_market_frame(value.SerializeToString())
    for key,feed in old['feeds'].items():
        assert normalise_feed(key,feed,old['currentTs'])==normalise_feed(key,new['feeds'][key],new['currentTs'])
    body=new['feeds']['2']['fullFeed']['marketFF']
    assert 'marketLevel' not in body and 'optionGreeks' not in body
    assert body['marketOHLC']['ohlc'][1]['vol']==10
    # Omitted/default scalar values do not become fabricated full fields.
    assert 'oi' not in new['feeds']['1']['fullFeed']['indexFF']


def test_market_info_frame_and_default_price_do_not_become_a_quote():
    value=pb.FeedResponse(currentTs=NOW)
    assert decode_market_frame(value.SerializeToString())['feeds']=={}
    value.feeds['empty'].ltpc.ltt=NOW
    d=decode_market_frame(value.SerializeToString())
    assert normalise_feed('empty',d['feeds']['empty'],NOW) is None
