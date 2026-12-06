# =============================================================================
# 1. IMPORT AF BIBLIOTEKER
# =============================================================================
# json læser porteføljefilen; datetime (dt) håndterer datoer.
import json, datetime as dt
# Path bruges til at finde filer relativt til dette script.
from pathlib import Path
# Streamlit (st) bygger brugerfladen og håndterer interaktion.
import streamlit as st
# yfinance (yf) henter historiske aktie- og valutakurser.
import yfinance as yf
# pandas (pd) håndterer tabeller og tidsserier.
import pandas as pd
# Plotly Express (px) bygger interaktive grafer.
import plotly.express as px

# =============================================================================
# 2. INITIALISERING OG KONFIGURATION
# =============================================================================
# Angiv browserfanens titel og brug hele sidens bredde.
st.set_page_config(page_title='Redemption Challenge 2027',layout='wide')
# Fælles købsdato og slutdato for alle porteføljer (ISO-format).
START='2026-12-03'
END='2027-06-07'
# Find portfolios.json ved siden af app.py, læs teksten og konvertér
# JSON til en Python-liste med porteføljer og deres beholdninger.
players=json.loads(Path(__file__).with_name('portfolios.json').read_text())

# =============================================================================
# 3. FUNKTION TIL HENTNING AF KURSDATA
# =============================================================================
# Cache gemmer funktionens resultat pr. symbol i 900 sekunder (15 minutter).
# Dermed undgås gentagne kald til Yahoo Finance ved genvisning af appen.
@st.cache_data(ttl=900)
# Funktionen modtager et aktie- eller valutasymbol og returnerer en tabel.
def prices(symbol):
    # Opret et Yahoo Finance-objekt for det ønskede symbol.
    t=yf.Ticker(symbol)
    # Hent historik fra START til den tidligste af dags dato og END.
    # Yahoo Finances slutdato er eksklusiv, så der lægges én dag til.
    # auto_adjust=False bevarer ujusterede lukkekurser; udbytter tilføjes senere.
    h=t.history(start=START,end=(min(dt.date.today(),dt.date.fromisoformat(END))+dt.timedelta(days=1)).isoformat(),auto_adjust=False)
    # Stop med en forklarende fejl, hvis der ikke findes kursdata.
    if h.empty:
        raise ValueError(f'Ingen kurser: {symbol}')
    # Fjern tidszone og klokkeslæt, så datoer kan sammenlignes på tværs af børser.
    h.index=h.index.tz_localize(None).normalize()
    # Returnér DataFrame med kurser, udbytter og øvrige historikfelter.
    return h

# =============================================================================
# 4. BRUGERFLADE: OVERSKRIFT OG OPDATERINGSKNAP
# =============================================================================
# Vis sidens overskrift.
st.title('Redemption Challenge 2027')
# Vis periode, rapporteringsvaluta og datakilde under overskriften.
st.caption('03.12.2026 → 07.06.2027 · DKK · Kursdata fra Yahoo Finance, muligvis forsinket')
# Ved klik: ryd kurscachen og kør hele Streamlit-scriptet igen.
if st.button('Opdater kurser'):
    st.cache_data.clear()
    st.rerun()

# =============================================================================
# 5. BEREGNING AF PORTEFØLJER
# =============================================================================
# results: liste med ranglistens nøgletal.
# curves: dictionary med indekserede tidsserier, én pr. portefølje.
# details: dictionary med detaljerede beholdningstabeller.
results=[]
curves={}
details={}
# Gennemløb alle porteføljer fra JSON-filen.
for p in players:
    # series gemmer aktiernes værdi over tid; rows gemmer detaljerne pr. aktie.
    series=[]
    rows=[]
    # Fang fejl pr. portefølje, så de øvrige stadig kan vises.
    try:
        # Gennemløb hver beholdning: ticker og investeret beløb i DKK.
        for ticker,amount in p['holdings']:
            # Hent kurshistorikken og konvertér købsdatoen til pandas Timestamp.
            h=prices(ticker)
            start=pd.Timestamp(START)
            # Kræv en faktisk kurs på den fælles købsdato.
            if start not in h.index:
                raise ValueError(f'Mangler startkurs: {ticker}')

            # 5a. VALUTA
            # Bestem handelsvaluta ud fra børsens ticker-suffiks.
            # Jardine Matheson er en særregel: USD trods Singapore-notering.
            currency=(
                'DKK' if ticker.endswith('.CO')
                else 'EUR' if ticker.endswith(('.DE','.AS','.PA','.MI'))
                else 'USD' if ticker == 'J36.SI' or '.' not in ticker
                else 'AUD' if ticker.endswith('.AX')
                else 'JPY' if ticker.endswith('.T')
                else 'HKD' if ticker.endswith('.HK')
                else 'SGD' if ticker.endswith('.SI') else None
            )
            # Afvis symboler, hvis valuta ikke kan bestemmes.
            if currency is None:
                raise ValueError(f'Ukendt valuta: {ticker}')
            # DKK får kurs 1; øvrige valutaer hentes som DKK pr. valutaenhed.
            # Tilpas valutadatoerne til aktiens handelsdatoer med seneste kendte kurs.
            fx=pd.Series(1.,index=h.index) if currency=='DKK' else prices(currency+'DKK=X')['Close'].reindex(h.index,method='ffill')
            # Afvis manglende valutakurser efter datotilpasning.
            if fx.isna().any():
                raise ValueError(f'Mangler valutakurs: {ticker}')

            # 5b. VÆRDI AF DEN ENKELTE BEHOLDNING
            # base: lukkekurs på købsdatoen i lokal valuta.
            # qty: antal (evt. brøkdele af) aktier købt for beløbet i DKK.
            # value: antal aktier gange kurs plus akkumuleret udbytte pr. aktie,
            # omregnet til DKK med hver dags valutakurs.
            # Udbytte på selve købsdatoen medregnes ikke.
            base=h.loc[start,'Close']
            qty=amount/(base*fx.loc[start])
            value=qty*(h['Close']+h['Dividends'].where(h.index>start,0).cumsum())*fx
            # Gem tidsserien under aktiens ticker og opbyg en række til detaljetabellen.
            series.append(value.rename(ticker))
            rows.append({'Aktie':ticker,'Startkurs':base,'Seneste kurs':h['Close'].iloc[-1],'Valuta':currency,'Kursdato':str(h.index[-1].date()),'Start DKK':amount,'Værdi DKK':value.iloc[-1],'Bidrag DKK':value.iloc[-1]-amount})

        # 5c. SAMLET PORTEFØLJEVÆRDI
        # Saml aktiernes tidsserier i kolonner, sortér efter dato og viderefør
        # seneste kendte værdi på dage uden handel. Fjern ufuldstændige rækker.
        # Summér værdierne pr. dato, beregn startkapitalen og indeksér til 100.
        # Gem detaljetabellen og beregn seneste værdi samt afkast i DKK og procent.
        frame=pd.concat(series,axis=1).sort_index().ffill().dropna()
        total=frame.sum(axis=1)
        initial=sum(a for _,a in p['holdings'])
        curves[p['name']]=100*total/initial
        details[p['name']]=pd.DataFrame(rows)
        results.append({'Deltager':p['name'],'Værdi DKK':total.iloc[-1],'Afkast DKK':total.iloc[-1]-initial,'Afkast %':100*(total.iloc[-1]/initial-1)})
    # Vis en advarsel med porteføljens navn og fejlbesked ved fejl.
    except Exception as e:
        st.warning(f"{p['name']}: {e}")

# =============================================================================
# 6. VISNING AF RESULTATER I STREAMLIT
# =============================================================================
# Vis resultaterne, hvis mindst én portefølje er beregnet.
if results:
    # Sortér ranglisten efter procentafkast (højeste først) og vis tabellen.
    ranking=pd.DataFrame(results).sort_values('Afkast %',ascending=False)
    st.subheader('Rangliste')
    st.dataframe(ranking,hide_index=True,use_container_width=True)
    # Tegn en interaktiv linjegraf med alle porteføljer, indekseret til 100.
    st.plotly_chart(px.line(pd.DataFrame(curves),labels={'value':'Indeks (start = 100)','index':'Dato','variable':'Deltager'}),use_container_width=True)
    # Gennemløb de detaljerede tabeller for hver portefølje.
    for name,table in details.items():
        # Vis tabellen i en sammenklappelig sektion, som starter åben.
        with st.expander(name,expanded=True):
            st.dataframe(table,hide_index=True,use_container_width=True)
else:
    # Hvis ingen porteføljer kunne beregnes, vis en informationsbesked.
    st.info('Ingen komplette kursserier endnu. Prøv igen senere.')

# =============================================================================
# 7. METODENOTE
# =============================================================================
# Vis beregningsforudsætninger nederst på siden.
st.caption('Brøkaktier, brutto udbytte uden geninvestering, ingen skat eller kurtage. Udbytte omregnes ved værdiansættelse. Jardine Matheson handles i USD i Singapore.')
