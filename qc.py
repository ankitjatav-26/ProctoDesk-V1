"""Conservative transcript QC. All time values are milliseconds."""
import re
import math

def stamp(ms):
    if ms is None: return "—"
    ms = int(ms)
    return f"{ms//60000:02d}:{ms//1000%60:02d}.{ms%1000:03d}"

def number(n):
    if isinstance(n, bool) or not isinstance(n, (int,float)) or not math.isfinite(n) or n < 0:
        raise ValueError("Invalid timestamp")
    return round(n)

def normalize(payload):
    if not isinstance(payload, dict): raise ValueError("Expected a JSON object.")
    raw = payload.get("sentences") or payload.get("utterances") or payload.get("paragraphs")
    if not raw and payload.get("words"):
        raw=[]; batch=[]
        for word in payload["words"]:
            if batch and (word.get("speaker") != batch[-1].get("speaker") or len(batch)>=30 or re.search(r"[.!?।]$",batch[-1].get("text",""))):
                raw.append({"text":" ".join(w["text"] for w in batch),"start":batch[0]["start"],"end":batch[-1]["end"],"speaker":batch[0].get("speaker"),"words":batch}); batch=[]
            batch.append(word)
        if batch: raw.append({"text":" ".join(w["text"] for w in batch),"start":batch[0]["start"],"end":batch[-1]["end"],"speaker":batch[0].get("speaker"),"words":batch})
    if not isinstance(raw,list) or not raw: raise ValueError("No timestamped sentences, utterances, paragraphs or words found.")
    out=[]
    for s in raw:
        if not isinstance(s,dict) or not isinstance(s.get("text"),str): raise ValueError("Invalid transcript segment.")
        start,end=number(s["start"]),number(s["end"])
        if end < start: raise ValueError("End before start.")
        words=[]
        for w in s.get("words") or []:
            ws,we=number(w["start"]),number(w["end"])
            if we < ws: raise ValueError("Word end before start.")
            words.append({"text":str(w.get("text","")),"start":ws,"end":we,"confidence":w.get("confidence"),"speaker":w.get("speaker")})
        labels={str(w["speaker"]) for w in words if w.get("speaker") is not None}
        speaker=str(s["speaker"]) if s.get("speaker") is not None else None
        if len(labels)==1 and not speaker: speaker=next(iter(labels))
        if len(labels)>1 or (speaker and labels and speaker not in labels): speaker=None
        out.append({"text":s["text"].strip(),"start":start,"end":end,"speaker":speaker,"words":words})
    return sorted(out,key=lambda s:s["start"])

def evidence(s, pattern=None):
    # Match against original recognized word sequence; never guess word-level time.
    parts=[]; offsets=[]; pos=0
    for w in s["words"]:
        t=w["text"].strip().lower()
        offsets.append((pos,pos+len(t),w)); parts.append(t); pos+=len(t)+1
    if pattern and parts:
        m=re.search(pattern," ".join(parts),re.I)
        if m:
            for a,b,w in offsets:
                if a <= (m.start("target") if "target" in m.groupdict() else m.start()) < b:
                    return {"time_ms":w["start"],"time":stamp(w["start"]),"precision":"word","text":s["text"],"speaker":s["speaker"],"confidence":w.get("confidence"),"segment_start_ms":s["start"]}
    return {"time_ms":s["start"],"time":stamp(s["start"]),"precision":"segment","text":s["text"],"speaker":s["speaker"],"confidence":None,"segment_start_ms":s["start"]}

def find_role(segs):
    candidates={}
    for s in segs:
        if s["start"] > 180000: break
        if s["speaker"] and re.search(r"taking your interview|technical interviewer|i(?: am|'m) (?:your|the) interviewer|मैं.{0,35}इंटरव्यू",s["text"],re.I):
            candidates[s["speaker"]]=candidates.get(s["speaker"],0)+1
    return next(iter(candidates)) if len(candidates)==1 else None

ASK = r"\b(?:can you|could you|please|show|share|join|turn on|keep|switch on|open|place|do you have|did you|tell me|try|let me see|i need to see|you can|make sure|enable|zoom)\b|दिखा|दिखाओ|दिखाइए|कर लो|करो|कर दीजिए|बताओ|खोल|रख दो|जॉइन|सवाल|कैन यू|बताओ|पता है|कैसे|तुमने|karo|dikha|dikhao|kar lo|batao|kholo"
NEG = r"\b(?:do not|don't|no need to|not necessary to|never|cannot|can't)\s+(?:need to\s+)?(?:show|share|join|turn on|open|scan|enable)|मत (?:कर|दिखा|खोल)|नहीं दिखाना|नहीं करना"
RULES = {
 "dual": (r"\b(?:join|connect|rejoin)\b|जॉइन|ज्वाइन|कनेक्ट",r"\b(?:phone|mobile|tablet|second device|another device|other device)\b|फोन|फ़ोन|मोबाइल|दूसरे डिवाइस"),
 "camera_request": (r"turn\s+on|switch\s+on|keep.{0,22}(?:on|enabled)|enable|ऑन|ऑल कर लो|चालू|on kar",r"camera|video|कैमरा|वीडियो"),
 "room": (r"360\s*(?:[-° ]?\s*degree)?|three sixty|थ्री सिक्स्टी|तीन सौ साठ|entire room|whole room|full room|पूरा कमरा|पूरे कमरे|room.{0,15}(?:360|view|around)|कमरा.{0,12}दिखा|room.{0,12}dikha",r"room|कमरा|कमरे|360|three sixty|थ्री सिक्स्टी"),
 "screen": (r"entire\s+screen|whole\s+screen|full\s+screen|complete\s+screen|पूरी\s+स्क्रीन|पूरा\s+स्क्रीन|entire desktop|whole desktop|puri screen|poori screen",r"share|शेयर|share karo|दिखा"),
 "gadgets": (r"earphones?|headphones?|bluetooth|gadgets?|other device|any.{0,8}device|extra device|ईयरफोन|हेडफोन|ब्लूटूथ|गैजेट|डिवाइस|ईयरफ़ोन",r"do you have|did you|any|apart from|connect|nearby|around|with you|तुमने|कोई|पास|है क्या|hai kya|connected"),
 "jee": (r"jee|जेईई|जे ई ई|जे का|j[e ] e|nta|एनटीए",r"score\s*card|result|percentile|portal|स्कोर\s*कार्ड|रिजल्ट|परसेंटाइल|पोर्टल"),
 "paper": (r"rough\s*paper|rough\s*sheet|calculation\s*(?:paper|sheet|page)|(?:paper|sheet|page).{0,45}(?:solv|calculat)|(?:solv|calculat).{0,45}(?:paper|sheet|page)|रफ\s*(?:पेपर|पेज)|(?:पेपर|कागज|कागज़).{0,45}(?:सॉल्व|हल|कैलकुलेशन)|(?:सॉल्व|हल).{0,45}(?:पेपर|कागज|कागज़)",r"show|दिखा|दिखाओ|dikha|let me see"),
 "cross": (r"approach|explain.{0,20}(?:answer|solution)|how did you (?:solve|get)|how.{0,15}solv|why.{0,20}(?:answer|value)|कैसे.{0,20}(?:सॉल्व|हल)|अप्रोच|एप्रोच|कैसे किया|कहाँ.{0,12}एरर",r"can you|tell|explain|how|why|बताओ|पता है|क्या|कैसे|देखो")
}
CHECKS = [
 ("introduction","Interviewer introduction","verbal"),
 ("interviewer_camera","Interviewer camera on","manual"),("candidate_camera","Candidate camera on","manual"),
 ("dual","Asked to join from another device","verbal"),("camera_request","Asked to keep camera ON","verbal"),
 ("clothes","Interviewer clothing according to guidelines","manual"),("background","Interviewer background according to guidelines","manual"),
 ("room","Asked for 360° / entire room","verbal"),("screen","Asked to share entire screen","verbal"),
 ("gadgets","Asked about nearby gadgets (desk inspection separate)","verbal"),("desk","Checked underneath desk via camera","manual"),
 ("jee","Asked for JEE scorecard / percentile","verbal"),("jee_verify","JEE verified by NTA or QR method","manual"),
 ("jee_math","JEE Maths percentile","score"),("jee_physics","JEE Physics percentile","score"),("jee_chemistry","JEE Chemistry percentile","score"),("jee_overall","JEE overall percentile","score"),
 ("12_physics","12th Physics","score"),("12_chemistry","12th Chemistry","score"),("12_math","12th Maths","score"),("12_pcm","12th PCM average","score"),("12_overall","12th overall percentage","score"),
 ("lighting","Interviewer camera angle and lighting","manual"),("paper","Asked to show maths calculation paper","verbal"),
 ("language","Communication language / rating","manual"),("attentive","Interviewer attentive","manual"),("repetition","Repeated questions across interviews","manual"),
 ("cross","Cross-questioned solutions","verbal"),("question_count","NSAT testing / at least 4 academic questions","manual"),
 ("sequence","Followed prescribed question sequence","manual"),("timing","Interview start and end on time","manual"),("outlook","Interviewer outlook","manual"),
 ("cheating","Candidate cheating","manual"),("duration","Interview longer than 45 minutes","duration"),("red_flags","Red flag count","manual"),("remarks","Subjective remarks / additional feedback","manual")
]
NUM_WORDS={"zero":0,"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10,"eleven":11,"twelve":12,"thirteen":13,"fourteen":14,"fifteen":15,"sixteen":16,"seventeen":17,"eighteen":18,"nineteen":19,"twenty":20,"thirty":30,"forty":40,"fifty":50,"sixty":60,"seventy":70,"eighty":80,"ninety":90,"hundred":100}
def explicit_number(text):
    t=text.lower().replace("-"," ")
    m=re.match(r"(\d{1,3}(?:\.\d+)?)\b",t)
    if m: return m.group(1),m.group(1)
    terms="|".join(sorted(NUM_WORDS,key=len,reverse=True))
    m=re.match(r"(?:"+terms+r")\b(?: (?:point|"+terms+r")\b)*",t)
    if not m:return None
    parts=m.group().split()
    if parts.count("point")>1:return None
    k=parts.index("point") if "point" in parts else len(parts)
    whole=parts[:k];frac=parts[k+1:]
    if len(whole)>2 or not whole or (len(whole)==2 and not (whole==["one","hundred"] or NUM_WORDS[whole[0]]>=20 and NUM_WORDS[whole[0]]%10==0 and NUM_WORDS[whole[1]]<10)):return None
    n=100 if whole==["one","hundred"] else sum(NUM_WORDS[w] for w in whole)
    if k<len(parts) and (not frac or any(NUM_WORDS[w]>9 for w in frac)):return None
    return str(n)+("."+ "".join(str(NUM_WORDS[w]) for w in frac) if frac else ""),m.group()

def analyse(segs, interviewer=None, duration_ms=None):
    labels=sorted({s["speaker"] for s in segs if s["speaker"]})
    suggested=find_role(segs)
    active=interviewer if interviewer in labels else None
    # Never promote a role guess or unidentified speaker to Yes.
    role=active
    rows=[]
    for key,title,kind in CHECKS:
        row={"id":key,"checkpoint":title,"kind":kind,"result":"Manual" if kind=="manual" else "Pending","evidence":[],"note":""}
        if kind=="manual":
            row["note"]="Requires reviewer verification; not inferred from transcript."
            if key=="jee_verify":
                row["evidence"]=[evidence(s,r"\bqr\b|क्यू\s*आर|\bnta\b|एनटीए") for s in segs if re.search(r"\bqr\b|क्यू\s*आर|\bnta\b|एनटीए",s["text"],re.I)][:5]
                row["note"]="QR/NTA mention is not proof of verification."
            if key=="question_count":
                p=r"\b(?:next|another|first|second)\s+question\b|question.{0,25}chat|chat.{0,25}question|(?:पहला|दूसरा|अगला|अनदर).{0,20}क्वेश्चन|(?:ये|यह).{0,12}वाला.{0,12}(?:ट्राई|सॉल्व|क्वेश्चन)"
                row["evidence"]=[evidence(s,p) for s in segs if (not role or s["speaker"]==role) and re.search(p,s["text"],re.I)][:25]
                row["note"]="Question transitions are leads, not a confirmed count. Chat/slide content may be absent."
            if key=="language":
                hs=[s for s in segs if (not role or s["speaker"]==role) and re.search(r"[\u0900-\u097f]|\b(?:aap|karo|karlo|dikhao|nahi|theek|haan)\b",s["text"],re.I)]
                es=[s for s in segs if (not role or s["speaker"]==role) and re.search(r"\b(?:you|can|your|the|please|what|how)\b",s["text"],re.I)]
                row["evidence"]=[evidence(s) for s in (hs[:1]+es[:1])]
                row["note"]=("Hindi + English indicators found. " if hs and es else "Language evidence may be incomplete. ")+"Reviewer assigns 0–3 communication rating."
        elif kind=="verbal":
            if key=="introduction":
                p=r"introduce myself|technical interviewer|taking your interview|i(?: am|'m) (?:your|the) interviewer|मैं.{0,35}इंटरव्यू"
                found=[(s,evidence(s,p)) for s in segs if re.search(p,s["text"],re.I) and not re.search(NEG,s["text"],re.I)]
            else:
                p,q=RULES[key];found=[]
                for s in segs:
                    t=s["text"]
                    if not (re.search(p,t,re.I) and re.search(q,t,re.I) and re.search(ASK,t,re.I)) or re.search(NEG,t,re.I): continue
                    anchor = r"360\s*(?:[-° ]?\s*degree)?|three sixty|थ्री सिक्स्टी|तीन सौ साठ" if key=="room" and re.search(r"360|three sixty|थ्री सिक्स्टी|तीन सौ साठ",t,re.I) else p
                    found.append((s,evidence(s,anchor)))
            trusted=[e for s,e in found if role and s["speaker"]==role and (e["confidence"] is None or not isinstance(e["confidence"],(int,float)) or e["confidence"]>=.65)]
            uncertain=[e for s,e in found if not role or s["speaker"] is None or s["speaker"]==role]
            row["evidence"]=(trusted+ [e for e in uncertain if e not in trusted])[:8]
            if trusted:
                row["result"]="Yes"
                row["note"]="Transcript evidence of request only; actual compliance not verified."
            elif row["evidence"]:
                row["note"]="Possible request. Confirm interviewer and wording."
            else:
                weak={"paper":r"(?:show|दिखा|dikha).{0,35}(?:paper|sheet|पेपर|कागज)|(?:paper|sheet|पेपर|कागज).{0,35}(?:show|दिखा|dikha)","screen":r"(?:share|शेयर).{0,25}(?:screen|स्क्रीन)|(?:screen|स्क्रीन).{0,25}(?:share|शेयर)","room":r"(?:show|दिखा).{0,25}(?:room|कमरा)|(?:room|कमरा).{0,25}(?:show|दिखा)"}.get(key)
                if weak:
                    row["evidence"]=[evidence(s,weak) for s in segs if (not role or s["speaker"] in (role,None)) and re.search(weak,s["text"],re.I) and not re.search(NEG,s["text"],re.I)][:6]
                row["note"]="Related phrase found; required scope or action is unclear." if row["evidence"] else "No matching evidence located. Review before marking No."
        elif kind=="score":
            row["result"]="Blank";row["note"]="Only explicit labelled values; confirm marks from original evidence."
            # Numeric statements only. Never convert raw marks to percentages.
            pats={
              "jee_math":r"\bjee\b.{0,25}\bmath(?:s|ematics)?\b.{0,25}(\d{1,3}(?:\.\d+)?)\s*percentile",
              "jee_physics":r"\bjee\b.{0,25}\bphysics\b.{0,25}(\d{1,3}(?:\.\d+)?)\s*percentile",
              "jee_chemistry":r"\bjee\b.{0,25}\bchemistry\b.{0,25}(\d{1,3}(?:\.\d+)?)\s*percentile",
              "jee_overall":r"\bjee\b.{0,75}?(\d{1,3}(?:\.\d+)?)\s*percentile",
              "12_pcm":r"\b(?:12th|twelfth|class 12)\b.{0,90}\bpcm\b.{0,25}?(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)",
              "12_overall":r"\b(?:12th|twelfth|class 12)\b.{0,45}\boverall\b.{0,25}?(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)",
            }
            p=pats.get(key)
            if p:
                vals=[]
                for s in segs:
                    if not role or not s["speaker"] or s["speaker"]==role: continue
                    m=re.search(p,s["text"],re.I)
                    if m and float(m.group(1))<=100 and not (key=="jee_overall" and re.search(r"maths?|physics|chemistry",s["text"],re.I)):
                        vals.append((m.group(1),evidence(s,re.escape(m.group(1)))))
                if key in {"12_overall","12_pcm"}:
                    for s in segs:
                        if not role or not s["speaker"] or s["speaker"]==role or not re.search(r"\b(?:12th|twelfth|class 12)\b",s["text"],re.I): continue
                        marker=r"\boverall\b" if key=="12_overall" else r"\bpcm\b"
                        m=re.search(marker+r"\s*(?:तो|is|was|का|को consider किया जाए तो|को कंसिडर किया जाए तो|was about|percentage|percent)?\s*",s["text"],re.I)
                        if not m:continue
                        value=explicit_number(s["text"][m.end():].strip())
                        if value and float(value[0])<=100:
                            # Require explicit percentage context, from statement or immediate preceding interviewer question.
                            prev=[x for x in segs if x["end"]<=s["start"] and s["start"]-x["end"]<12000 and x["speaker"]==role]
                            context=bool(re.search(r"percent|%|परसेंट",s["text"],re.I)) or any(re.search(r"percent|%|परसेंट",x["text"],re.I) for x in prev)
                            if context and not any(v==value[0] for v,_ in vals):vals.append((value[0],evidence(s,marker+r".{0,50}?(?P<target>"+re.escape(value[1].split()[0])+r")\b")))
                if vals:
                    row["evidence"]=[e for _,e in vals][:8]
                    if len({v for v,_ in vals})==1:
                        row["result"]=vals[0][0];row["note"]="Explicit candidate-stated value; not document-verified."
                    else: row["note"]="Conflicting values; verify manually."
        elif key=="duration":
            if duration_ms is not None:
                row["result"]="Yes" if duration_ms>2700000 else "No";row["note"]="Media duration: "+stamp(duration_ms)+". Check whether waiting time should be excluded."
            else:
                row["note"]="Last speech timestamp "+stamp(segs[-1]["end"])+"; recording length not established."
        rows.append(row)
    return {"rows":rows,"speakers":labels,"suggested_interviewer":suggested,"interviewer":role,"last_speech_ms":max(s["end"] for s in segs),"duration_ms":duration_ms,"segments":segs}
