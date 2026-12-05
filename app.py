import json, datetime as dt
from pathlib import Path
import streamlit as st
import yfinance as yf
import pandas as pd
import plotly.express as px
st.set_page_config(page_title='Redemption Challenge 2027',layout='wide')
START='2026-12-03'; END='2027-06-07'
players=json.loads(Path(__file__).with_name('portfolios.json').read_text())
@st.cache_data(ttl=900)
def prices(symbol):
    t=yf.Ticker(symbol)
    h=t.history(start=START,end=(min(dt.date.today(),dt.date.fromisoformat(END))+dt.timedelta(days=1)).isoformat(),auto_adjust=False)
    if h.empty: raise ValueError(f'Ingen kurser: {symbol}')
    h.index=h.index.tz_localize(None).normalize()
    return h
st.title('Redemption Challenge 2027')
st.caption('03.12.2026 → 07.06.2027 · DKK · Kursdata fra Yahoo Finance, muligvis forsinket')
if st.button('Opdater kurser'): st.cache_data.clear(); st.rerun()
results=[]; curves={}; details={}
for p in players:
    series=[]; rows=[]
    try:
        for ticker,amount in p['holdings']:
            h=prices(ticker); start=pd.Timestamp(START)
            if start not in h.index: raise ValueError(f'Mangler startkurs: {ticker}')
            currency='DKK' if ticker.endswith('.CO') else 'EUR' if ticker.endswith(('.DE','.AS','.PA','.MI')) else 'USD' if ticker == 'J36.SI' or '.' not in ticker else 'AUD' if ticker.endswith('.AX') else 'JPY' if ticker.endswith('.T') else 'HKD' if ticker.endswith('.HK') else 'SGD' if ticker.endswith('.SI') else None
            if currency is None: raise ValueError(f'Ukendt valuta: {ticker}')
            fx=pd.Series(1.,index=h.index) if currency=='DKK' else prices(currency+'DKK=X')['Close'].reindex(h.index,method='ffill')
            if fx.isna().any(): raise ValueError(f'Mangler valutakurs: {ticker}')
            base=h.loc[start,'Close']; qty=amount/(base*fx.loc[start]); value=qty*(h['Close']+h['Dividends'].where(h.index>start,0).cumsum())*fx
            series.append(value.rename(ticker)); rows.append({'Aktie':ticker,'Startkurs':base,'Seneste kurs':h['Close'].iloc[-1],'Valuta':currency,'Kursdato':str(h.index[-1].date()),'Start DKK':amount,'Værdi DKK':value.iloc[-1],'Bidrag DKK':value.iloc[-1]-amount})
        frame=pd.concat(series,axis=1).sort_index().ffill().dropna(); total=frame.sum(axis=1); initial=sum(a for _,a in p['holdings']); curves[p['name']]=100*total/initial; details[p['name']]=pd.DataFrame(rows); results.append({'Deltager':p['name'],'Værdi DKK':total.iloc[-1],'Afkast DKK':total.iloc[-1]-initial,'Afkast %':100*(total.iloc[-1]/initial-1)})
    except Exception as e: st.warning(f"{p['name']}: {e}")
if results:
    ranking=pd.DataFrame(results).sort_values('Afkast %',ascending=False); st.subheader('Rangliste'); st.dataframe(ranking,hide_index=True,use_container_width=True)
    st.plotly_chart(px.line(pd.DataFrame(curves),labels={'value':'Indeks (start = 100)','index':'Dato','variable':'Deltager'}),use_container_width=True)
    for name,table in details.items():
        with st.expander(name,expanded=True): st.dataframe(table,hide_index=True,use_container_width=True)
else: st.info('Ingen komplette kursserier endnu. Prøv igen senere.')
st.caption('Brøkaktier, brutto udbytte uden geninvestering, ingen skat eller kurtage. Udbytte omregnes ved værdiansættelse. Jardine Matheson handles i USD i Singapore.')
