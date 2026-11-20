from datetime import date, datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app.services import daily_closing_delivery as closing, telegram_alerts as alerts
from app.services.telegram_bot import TelegramBotClient, TelegramDeliveryUncertain
from app.services.market_data_freshness import INDIA_TIME


def pdf_bytes(day='18 Nov 2026', pages=3):
    writer=PdfWriter()
    for _ in range(pages):
        page=writer.add_blank_page(width=595.92,height=841.92)
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
        stream=DecodedStreamObject();stream.set_data(f'BT /F1 12 Tf 20 800 Td (TradON Daily closing report {day}) Tj ET'.encode())
        page[NameObject('/Contents')]=writer._add_object(stream)
    out=BytesIO();writer.write(out);return out.getvalue()


@pytest.fixture
def report(tmp_path,monkeypatch):
    monkeypatch.setattr(closing,'REPORT_DIRECTORY',tmp_path)
    reference=tmp_path/'reference.pdf';reference.write_bytes(pdf_bytes('16 Nov 2026'))
    monkeypatch.setattr(closing,'LAYOUT_REFERENCE',reference)
    path=tmp_path/'TradON_Daily_Closing_18Nov2026_navy.pdf';path.write_bytes(pdf_bytes())
    return path


def test_document_upload_is_original_pdf_and_requires_provider_ack(monkeypatch):
    bot=TelegramBotClient('fixture-not-real');request=Mock(return_value={'message_id':91})
    monkeypatch.setattr(bot,'_request',request)
    assert bot.send_document('chat',b'%PDF-fixture','report.pdf','caption')=='91'
    assert request.call_args.args==('sendDocument',{'chat_id':'chat','caption':'caption'})
    assert request.call_args.kwargs['files']=={'document':('report.pdf',b'%PDF-fixture','application/pdf')}
    request.return_value=None
    with pytest.raises(TelegramDeliveryUncertain):bot.send_document('chat',b'%PDF-fixture','report.pdf','caption')


def test_approval_binds_exact_pdf_session_and_layout(report):
    session=date(2026,11,18);now=datetime(2026,11,18,20,45,tzinfo=INDIA_TIME)
    with pytest.raises(FileNotFoundError):closing.checked_document(report,session)
    closing.approve_report(report,session,now)
    assert closing.checked_document(report,session)==report.read_bytes()
    report.write_bytes(report.read_bytes()+b'\n')
    with pytest.raises(ValueError,match='changed'):closing.checked_document(report,session)


@pytest.mark.parametrize('day,pages',[('17 Nov 2026',3),('18 Nov 2026',2),('18 Nov 2026',4)])
def test_missing_page_or_old_session_is_rejected(report,day,pages):
    report.write_bytes(pdf_bytes(day,pages))
    with pytest.raises(ValueError):closing.validate_report(report,date(2026,11,18))


def test_sender_obeys_policy_and_dry_run_without_transmission(report,monkeypatch):
    session=date(2026,11,18);now=datetime(2026,11,18,20,45,tzinfo=INDIA_TIME)
    closing.approve_report(report,session,now)
    policy=SimpleNamespace(enabled=True)
    monkeypatch.setattr(alerts,'get_or_create_market_pulse_policy',lambda db:policy)
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda db,p:[SimpleNamespace(recipient_id='1')])
    send=Mock();monkeypatch.setattr(alerts,'_deliver_event',send)
    assert closing.deliver_report(None,report,session,now)['status']=='READY'
    send.assert_not_called()
    policy.enabled=False
    assert closing.deliver_report(None,report,session,now,send=True)['status']=='POLICY_DISABLED'
    send.assert_not_called()


def test_one_pdf_per_session_recipient_and_no_ambiguous_retry(monkeypatch):
    recipient=SimpleNamespace(chat_id='private',recipient_id='1')
    delivery=SimpleNamespace(status='SENDING')
    db=SimpleNamespace(scalar=Mock(side_effect=['claimed',None]),commit=Mock(),get=Mock(return_value=delivery))
    monkeypatch.setattr(alerts,'_eligible_recipients',lambda *_:[recipient])
    bot=SimpleNamespace(send_document=Mock(return_value='72'))
    monkeypatch.setattr(alerts,'TelegramBotClient',lambda _:bot)
    arguments=dict(event_key='daily-closing-pdf:2026-11-18',category='DAILY_CLOSING_PDF',message='caption',document=('report.pdf',b'%PDF-fixture'))
    assert alerts._deliver_event(db,'fixture',None,**arguments)['sent']==1
    assert alerts._deliver_event(db,'fixture',None,**arguments)['skipped']==1
    bot.send_document.assert_called_once()
    assert delivery.status=='SENT'
    db.scalar=Mock(return_value='claim2');bot.send_document.side_effect=TelegramDeliveryUncertain('unknown')
    assert alerts._deliver_event(db,'fixture',None,**arguments)['failed']==1
    assert delivery.status=='UNKNOWN'


def test_old_report_cannot_be_relabelled_as_current(report,monkeypatch):
    monkeypatch.setattr(closing,'checked_document',Mock(side_effect=AssertionError('must reject before reading')))
    result=closing.deliver_report(None,report,date(2026,11,17),datetime(2026,11,18,20,45,tzinfo=INDIA_TIME),send=True)
    assert result['status']=='SESSION_MISMATCH'
