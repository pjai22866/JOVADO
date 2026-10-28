"""Project the official protobuf to needed fields without rendering market depth."""
def decode_market_frame(message):
    from upstox_client.feeder.proto import MarketDataFeedV3_pb2
    frame=MarketDataFeedV3_pb2.FeedResponse.FromString(message)
    result={'currentTs':frame.currentTs,'feeds':{}}
    def fields(obj,names):
        return {f.name:value for f,value in obj.ListFields() if f.name in names}
    for key,feed in frame.feeds.items():
        if feed.HasField('fullFeed'):
            full=feed.fullFeed
            kind='marketFF' if full.HasField('marketFF') else 'indexFF' if full.HasField('indexFF') else None
            if kind is None:continue
            body=getattr(full,kind)
            value=fields(body,{'atp','vtt','oi'})
            value['ltpc']=fields(body.ltpc,{'ltp','cp','ltt'})
            value['marketOHLC']={'ohlc':[fields(bar,{'interval','open','high','low','close','vol','ts'}) for bar in body.marketOHLC.ohlc]}
            result['feeds'][key]={'fullFeed':{kind:value}}
        elif feed.HasField('ltpc'):
            result['feeds'][key]={'ltpc':fields(feed.ltpc,{'ltp','cp','ltt'})}
    return result
