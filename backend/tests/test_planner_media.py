from datetime import date
from io import BytesIO
from PIL import Image
from pypdf import PdfReader
import pytest
from app.services.planner_media import blocks,clean,plan_images,plan_pdf,freeze_media

SOURCE=['TradON • Planner\nData as of: 20-11-26\n\n🟢 PRIORITY REVIEW · 1 cycles\n\n• TEST · ₹123.45 · Healthcare\nBULLISH · starts 23-11-26\n6Y · 83.3% win · avg 12.34% · worst -4.56%\nDaily ALIGNED · Weekly ALIGNED · Delivery RISING · OBV RISING\n\nNext check: review chart\nPart 1/1']

def test_planner_pdf_retains_every_field_and_is_searchable():
    text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(plan_pdf(SOURCE,'Saturday GCD Planner','Data as of 20-11-26',cream=True))).pages)
    for word in ('TEST','123.45','Healthcare','BULLISH','23-11-26','6Y','83.3%','12.34%','-4.56%','Daily ALIGNED','Weekly ALIGNED','Delivery RISING','OBV RISING','Next check: review chart'):
        assert word in text

def test_image_pagination_and_single_long_word_are_lossless():
    source=['\n\n'.join(f'• STOCK{i}\n'+('Very long risk and confirmation detail '*20) for i in range(18))]
    pages=plan_images(source,'Monthly Seasonality Plan','Target December 2026 | Data as of 20-11-26')
    assert len(pages)>1
    assert all(Image.open(BytesIO(page)).size==(1500,1620) for page in pages)
    from PIL import ImageDraw
    from app.services.planner_media import wrap
    from app.services.morning_brief_image import _font
    draw=ImageDraw.Draw(Image.new('RGB',(1,1)));word='LONGSYMBOL'*50
    assert ''.join(wrap(draw,word,_font(20,False),300))==word

def test_frozen_source_and_corrupt_media_cannot_change_on_retry(tmp_path):
    saved=freeze_media(tmp_path,SOURCE,'Planner','Dated',images=False)
    assert freeze_media(tmp_path,SOURCE,'Planner','Dated',images=False)==saved
    with pytest.raises(ValueError,match='different source'):freeze_media(tmp_path,['Changed'],'Planner','Dated')
    (tmp_path/'planner.pdf').write_bytes(b'changed')
    with pytest.raises(ValueError,match='media changed'):freeze_media(tmp_path,SOURCE,'Planner','Dated')

def test_monthly_summary_labels_selection_and_preserves_all_categories():
    from app.services.planner_media import monthly_summary
    messages=['Target: December 2026 · 3 stocks\n\n🟢 MOST PRIORITY · 1 stocks\n\n• FIRST\nDaily ALIGNED\n\n📈 BULLISH F&O · 1 stocks\n\n• SECOND\nVolume 2×\n\n📉 BEARISH F&O · 1 stocks\n\n• THIRD\nOBV FALLING']
    summary=monthly_summary(messages)
    assert len(summary)==5 and all('PDF' in s for s in summary)
    assert 'FIRST' in summary[1] and 'SECOND' in summary[2] and 'THIRD' in summary[2]
    assert 'SUMMARY ONLY' in summary[0]

def test_legacy_complete_partial_and_uncertain_deliveries_are_not_resent(monkeypatch):
    from types import SimpleNamespace
    import app.services.telegram_alerts as alerts
    from app.services.planner_media import deliver_planner
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda db,p:[SimpleNamespace(recipient_id='recipient')])
    monkeypatch.setattr(alerts,'_deliver_event',lambda *a,**k:pytest.fail('Must not resend existing or uncertain deliveries'))
    class DB:
        def __init__(self,states,uncertain=None):self.states=states;self.uncertain=uncertain
        def scalar(self,*a):return self.uncertain
        def scalars(self,*a):return self.states
    def run(db,messages):return deliver_planner(db,'unused',None,messages=messages,title='Planner',subtitle='dated',key='new:date',category='PLANNER',legacy_prefix='legacy:date:')
    assert run(DB(['SENT']),['one'])['status']=='ALREADY_DELIVERED'
    assert run(DB(['SENT']),['one','two'])['status']=='DELIVERY_REVIEW'
    assert run(DB([],uncertain='pending'),['one'])['status']=='DELIVERY_REVIEW'


def test_images_only_monthly_delivery_does_not_send_pdf(monkeypatch,tmp_path):
    from types import SimpleNamespace
    import app.services.telegram_alerts as alerts
    import app.services.planner_media as media
    import app.services.local_reports as local
    monkeypatch.setattr(local,'ROOT',tmp_path)
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda db,p:[SimpleNamespace(recipient_id='r')])
    def freeze(directory,*args,**kwargs):
        directory.mkdir(parents=True,exist_ok=True)
        (directory/'p.png').write_bytes(b'image')
        return {'images':['p.png'],'pdf':'not-sent.pdf','source_parts':1}
    monkeypatch.setattr(media,'freeze_media',freeze)
    calls=[]
    def deliver(*a,**kw):
        calls.append(kw)
        return {'sent':1,'failed':0,'skipped':0}
    monkeypatch.setattr(alerts,'_deliver_event',deliver)
    class DB:
        def scalar(self,*a):return None
        def scalars(self,*a):return []
    result=media.deliver_planner(DB(),'unused',None,messages=['test'],title='Monthly',subtitle='dated',key='test:month',category='PLAN',legacy_prefix='old:',images=True,send_pdf=False)
    assert result['status']=='READY'
    assert len(calls)==1 and 'photo' in calls[0] and 'document' not in calls[0]
    assert 'PDF follows' not in calls[0]['message']
