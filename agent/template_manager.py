"""Reusable legal document template manager.

Treats uploaded PDFs/DOCX files strictly as layout & legal-wording templates
(never as permanent client records). Automatically parameterizes client-specific
tokens into {{placeholder}} fields so new drafts are populated solely from each
new client's Case Information Form.
"""

import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
CUSTOM_TEMPLATES_FILE = TEMPLATES_DIR / "custom_templates.json"


# ---------------------------------------------------------------------------
# BUILT-IN REUSABLE TEMPLATES (ZERO HARDCODED CLIENT RECORDS)
# ---------------------------------------------------------------------------

SARFAESI_14_TEMPLATE = """[RIGHT] {{loan_account_no}}

# प्रकरण संक्षिप्त विवरण तालिका

| क्र.सं. | विवरण | जानकारी |
| :--- | :--- | :--- |
| 1 | बैंक / संस्था का नाम | **{{applicant_name}}** |
| 2 | ऋणी का नाम व पता | {{borrowers_table_block}} |
| 3 | ऋण देने की दिनांक | {{sanction_date}} |
| 4 | ऋण दी गई राशि | {{sanction_amount_display}} |
| 5 | एन. पी. ए. की दिनांक | {{npa_date}} |
| 6 | सिक्योरिटाईजेशन एक्ट की धारा 13(2) के अन्तर्गत ऋणी को रजिस्टर्ड नोटिस देने की दिनांक | {{sec_13_2_date}} |
| 7 | धारा 13(2) के तहत डिमांड नोटिस की तामील हुई या नहीं | {{sec_13_2_served}} |
| 8 | सिक्योरिटाईजेशन एक्ट की धारा 13(4) के अन्तर्गत ऋणी को रजिस्टर्ड पजेशन नोटिस देने की दिनांक | {{sec_13_4_date}} |
| 9 | धारा 13(4) के तहत कब्जा नोटिस की तामील हुई या नहीं | {{sec_13_4_served}} |
| 10 | ऋण से वसूल की जाने वाली कुल राशि | {{total_claim_display}} |
| 11 | ऋण के बदले जिस व्यक्ति ने गारण्टी दी उनका नाम व पता | {{guarantor_block}} |
| 12 | ऋण के बदले रहन रखी सम्पत्ति का विवरण जिनका कब्जा लेना है | {{property_details}} |
| 13 | सम्बंधित थाना | {{police_station}} |
| 14 | लोन नम्बर | {{loan_account_no}} |

---PAGEBREAK---

**सेवामें,**

[CENTER] **{{court_heading}}**

**__विषय:— प्रार्थना पत्र अंतर्गत धारा–14 वित्तिय आस्तियों का प्रतिभूतिकरण और पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002__**

**महोदय,**

1. {{applicant_name}} अपने बकायेदारों (defaulters) के खिलाफ संपत्ति का कब्जा लेने के लिए प्रार्थना पत्र *"अंतर्गत धारा–14 वित्तिय आस्तियों का प्रतिभूतिकरण और पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002"* के तहत माननीय न्यायालय के समक्ष प्रार्थना पत्र पेश करना चाहती है।

2. यह कि उक्त प्रार्थना पत्र पेश करने के लिए, {{applicant_name}} ने {{applicant_name}} की तरफ से पेश होने, पक्ष रखने और कार्रवाई करने के लिए वकील/एडवोकेट नियुक्त करने का फैसला किया है।

3. इसलिए, मैं {{authorized_officer_full}}, {{applicant_name}} में अधिकृत व्यक्ति होने से, मेरे द्वारा नियुक्त अधिवक्ता **{{advocate_name}}** को अधिकृत और नियुक्त करता हूँ कि वे मेरी अनुपस्थिति में {{applicant_name}} की ओर से उक्त मामले में कार्रवाई व पैरवी करें, पेश होएं, बहस करें और मामले का संचालन करें।

**धन्यवाद**
[RIGHT] **हस्ताक्षर**

---PAGEBREAK---

**सेवामें,**

[CENTER] **{{court_heading}}**
[CENTER] **प्रकरण संख्या— {{case_number}}**

[CENTER] **{{applicant_name}}**

{{applicant_description}}

[RIGHT] **—प्रार्थी**

[CENTER] **बनाम**

{{respondents_numbered_block}}

[RIGHT] **—अप्रार्थीगण**

### प्रार्थना पत्र अंतर्गत धारा–14 वित्तिय आस्तियों का प्रतिभूतिकरण और पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002

महोदय जी,

प्रार्थी वित्तिय संस्था की ओर से निम्नलिखित निवेदन हैं कि:—

1. यह कि प्रार्थना पत्र *"वित्तिय आस्तियों का प्रतिभूतिकरण और पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002"* की धारा–14 के तहत प्रार्थी के प्राधिकृत अधिकारी {{authorized_officer_full}} के माध्यम से दायर किया जा रहा है।

2. यह कि प्रार्थी **{{applicant_name}}** कंपनी एक्ट 2013 / संबंधित विधि के तहत निगमित एवं पंजीकृत संस्था है। प्रार्थी वित्तिय संस्था के प्राधिकृत अधिकारी {{authorized_officer_name}} हैं। वह रिकॉर्ड के आधार पर प्रार्थना पत्र के सभी तथ्यों से परिचित हैं व उनको प्रार्थी कार्यालय की ओर से साक्ष्य देने व प्रार्थना पत्र पर हस्ताक्षर व सत्यापन करने का अधिकार है। इन्हें प्रार्थना पत्र के निपटारे तक समस्त कार्यवाही करने का पूर्ण अधिकार प्राप्त है।

3. {{assignment_paragraph_app}}

4. अप्रार्थी संख्या–1 मुख्य ऋणी तथा अन्य सह–ऋणी व गारंटर हैं। अप्रार्थीगण ने सम्पत्ति को गिरवी रखकर वित्तीय सहायता पाने के लिए **{{lender_for_sanction}}** से संपर्क किया था। संपत्ति की कीमत और अन्य आय को देखते हुए वित्तीय संस्थान ने दिनांक **{{sanction_date}}** को **{{sanction_amount_display}}** का ऋण मंजूर किया। दस्तावेज़ों और प्रक्रिया की जाँच–पड़ताल के बाद ऋण मंजूर कर जारी किया गया। साथ ही अप्रार्थीगण ने ऋण व उसके मय ब्याज के पुर्नभुगतान हेतु सिक्योरिटी के रूप में अपनी अचल सम्पत्ति को रहन रखकर उस पर निर्मित भवन व ढांचा आदि को भी गिरवीकृत किया, जिसका विवरण नीचे वर्णित हैं:—

#### अनुसूची–क : ऋणी द्वारा ली गई क्रेडिट सुविधाओं का विवरण:—

| S NO. | Nature of loan | Sanction date | Sanction Amount | Loan A/C NO. |
| :--- | :--- | :--- | :--- | :--- |
| 1. | {{loan_product}} | {{sanction_date}} | {{sanction_amount_table}} | {{loan_account_no}} |

#### अनुसूची–ख : —:बंधक सम्पति का विवरण :—

| S NO. | IMMOVABLE PROPERTY | TITLE HOLDER |
| :--- | :--- | :--- |
| 1. | Mortgage Property Details<br>{{property_details}}<br>**BOUNDARIES AS FOLLOWS:-**<br>EAST: {{boundary_east}}<br>WEST: {{boundary_west}}<br>NORTH: {{boundary_north}}<br>SOUTH: {{boundary_south}} | {{property_owner}} |

यह कि ऋण लेने वाले ने अपनी सम्पति पर प्रतिभूति हित सर्जित किया है जो सम्पति {{property_details}} में स्थित है। आवासीय/अचल सम्पत्ति जिसमें भूमि, भवन एवं ढांचा आदि सम्पति के विभिन्न अंग हैं।

5. यह कि उक्त प्रतिभूत आस्ति के विरुद्ध बकाया राशि कुल बकाया दिनांक {{claim_cutoff_date}} को **{{total_claim_display}}** हैं, अप्रार्थीगण नियमित रूप से उक्त ऋण का भुगतान नहीं कर सके और भुगतान के व्यतिक्रम एवं अतिदेय होने पर दिनांक **{{npa_date}}** को एनपीए (गैर–निष्पादित संपत्ति)/अक्रियान्वित आस्ति में वर्गीकृत कर दिया है। अप्रार्थीगण के खाते में दिनांक {{claim_cutoff_date}} को बकाया राशि **{{total_claim_display}}** तक शेष देय हैं व दिनांक {{interest_from_date}} से आगे का ब्याज व खर्चे आदि सहित राशि का भुगतान करने के लिये अप्रार्थीगण जिम्मेदार हैं।

6. यह कि प्रार्थी **{{applicant_name}}** ने SARFAESI ACT की धारा–13(2) के अंतर्गत नोटिस दिनांक **{{sec_13_2_date}}** को जारी किया, जिसमें अप्रार्थीगण से 60 दिनों के भीतर–भीतर अपनी पूरी देनदारियों को चुकाने के लिए कहा गया था। उक्त नोटिस धारा–13(2) के अनुसार उक्त प्रतिभूत आस्ति के विरुद्ध कुल बकाया दिनांक {{claim_cutoff_date}} को **{{total_claim_display}}** है जिसका उल्लेख उक्त 13(2) नोटिस में किया गया है। उक्त नोटिस अप्रार्थीगण को प्रेषित किया गया तथा विधिवत तामील भी किया गया, लेकिन नोटिस प्राप्ति के बाद भी देय राशि का भुगतान नहीं किया गया। नोटिस की प्रति संलग्न है।

7. यह कि उक्त नोटिस दिनांक **{{sec_13_2_date}}** को अप्रार्थीगण को उक्त एक्ट की धारा–13(2) के तहत जारी नोटिस के जवाब में प्रार्थी को आज दिनांक तक कोई स्वीकार्य जवाब / भुगतान प्राप्त नहीं हुआ है।

8. यह कि प्रार्थी द्वारा उक्त SARFAESI एक्ट की धारा–13(2) के तहत जारी डिमांड नोटिस का पालन न करने पर प्रार्थी ने SARFAESI एक्ट की धारा–13(4) के तहत दिनांक **{{sec_13_4_date}}** को कब्जा नोटिस जारी करके प्रतिभूत आस्ति का सांकेतिक कब्जा ले लिया है और एक्ट व नियमों के प्रावधानों का पालन किया गया है। अप्रार्थी प्रतिभूत आस्ति का शांतिपूर्ण भौतिक कब्जा सौंपने में विफल रहे। इसलिए SARFAESI एक्ट की धारा–14 के तहत यह प्रार्थना पत्र माननीय न्यायालय में पेश किया जा रहा है।

9. यह कि माननीय सुप्रीम कोर्ट ने **"Authorised Officer, Indian Bank VS D. Visalakshi reported in (2019) 20 SCC 47"** मामले में यह माना कि SARFAESI एक्ट की धारा–14 के तहत प्रार्थना पत्र मुख्य न्यायिक मजिस्ट्रेट के पास भी दायर किया जा सकता है। संबंधित प्रतिभूत आस्ति और उनसे जुड़े अन्य दस्तावेज़ माननीय न्यायालय के अधिकार क्षेत्र में ही स्थित होकर निष्पादित किए गए हैं।

10. यह कि प्रार्थी माननीय न्यायालय से अनुरोध करता है कि SARFAESI एक्ट की धारा–14 के तहत माननीय अधिकारी को प्राप्त शक्तियों का प्रयोग करते हुए, ऊपर बताई गई संपत्तियों का कब्ज़ा हासिल करने के आदेश फरमाया जावे।

11. यह कि उपरोक्त वर्णित स्थितियों को देखते हुए, यह उचित और जरूरी है कि माननीय न्यायालय कोर्ट कमिश्नर को रिसीवर के तौर पर नियुक्त करने का आदेश फरमावे व परिसर का कब्जा लेने के लिए दरवाज़ा तोड़ने और संबंधित पुलिस स्टेशन **{{police_station}}** से पुलिस मदद लेने की अनुमति दी जाए, साथ ही अन्य आदेश भी पारित किए जाएं जो प्रार्थी के लिए माननीय न्यायालय को उचित व न्यायपूर्ण लगें ताकि प्रार्थी को न्याय मिल सके।

#### प्रार्थना:—

इसलिए विनम्रतापूर्वक प्रार्थना है कि माननीय न्यायालय कृपया:—

(1) यह कि माननीय न्यायालय बेलिफ/कोर्ट कमिश्नर को "रिसीवर" के तौर पर नियुक्त करे, ताकि वे अनुसूची–क व ख में बताई गई गिरवी रखी संपत्ति/प्रतिभूत आस्ति का भौतिक कब्जा ले सकें, व उन्हें ताला तोड़ने, परिसर खोलने, इन्वेंट्री बनाने और जरूरत पड़ने पर पंचनामा तैयार करने का अधिकार हो, और वे सुरक्षित आस्ति का कब्जा प्रार्थी के अधिकृत अधिकारी को सौंप सकें।

(2) यह कि माननीय न्यायालय बेलिफ/कोर्ट कमिश्नर को यह अधिकार प्रदान करे कि माननीय न्यायालय द्वारा पारित आदेश को लागू करने के लिए संबंधित पुलिस स्टेशन **{{police_station}}** से जरूरी पुलिस सहायता और सुरक्षा प्राप्त कर सकें।

(3) यह कि माननीय न्यायालय से अनुरोध है कि अनुसूची–ख में बताई गई संपत्ति का कब्जा रिसीवर के जरिए सुरक्षित करने का आदेश फरमावे और SARFAESI एक्ट, 2002 की धारा–14 माननीय न्यायालय को मिली शक्तियों का इस्तेमाल करते हुए संपत्ति और दस्तावेज प्रार्थी को सौंप दें, क्योंकि प्रतिभूत आस्ति माननीय न्यायालय के अधिकार क्षेत्र में होकर माननीय न्यायालय को उक्त प्रार्थना पत्र की सुनवाई करने और विचार करने का अधिकार प्राप्त है।

(4) यह कि माननीय न्यायालय से अनुरोध है कि अप्रार्थीगण को निर्देश देवे कि अप्रार्थीगण, उनके एजेंट, कर्मचारी, व उनके माध्यम से दावा करने वाला कोई भी व्यक्ति उक्त गिरवी संपत्तियों पर कब्जा लेते समय कोई बाधा न डाले व कोई रुकावट उत्पन्न न करें।

(5) यह कि माननीय न्यायालय कब्जा हासिल करने के लिए, तथ्यों और परिस्थितियों को देखते हुए प्रार्थी के पक्ष में अन्य आदेश फरमावे ताकि प्रार्थी को न्याय मिल सके।

(6) यह कि प्रार्थना पत्र का खर्च व अन्य दाद अप्रार्थीगण से प्रार्थी को दिलाई जावें।

(7) यह कि दिनांक 16.08.2016 को भारत का राजपत्र असाधारण भाग–2, खण्ड–1, संख्या–51 के तहत वित्तिय आस्तियों का प्रतिभूतिकरण एवं पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002 में संशोधन किये गये हैं। उक्त संशोधन एक्ट की धारा–12 जो निम्न प्रकार से हैं:—

**Sec. 12 - In the principal Act, in section 14, in sub-section (1)—**
**(i) In the second proviso, after the words "secured assets", the words "within a period of thirty days from the date of application" shall be inserted;**
**(ii) After the second proviso, the following proviso shall be inserted, namely:— "Provided further that if no order is passed by the Chief Metropolitan Magistrate or District Magistrate within the said period of thirty days for reasons beyond his control, he may, after recording reasons in writing for the same, pass the order within such further period but not exceeding in aggregate sixty days."**

इस संशोधन के पश्चात श्रीमान से प्रार्थना–पत्र पर अविलम्ब कार्यवाही करने की अपेक्षा है।

अतः प्रार्थना पत्र में वर्णित उपरोक्त सम्पत्ति जिसका विवरण प्रार्थना पत्र की पैरा संख्या–4 में दिया गया हैं, जिसका कब्जा अप्रार्थीगण से प्राप्त कर प्रार्थी बैंक/वित्तीय संस्था को या उसके द्वारा नियुक्त व्यक्ति को दिलाने की कृपा करावें।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर**

### सत्यनिष्ठ प्रतिज्ञान

मैं, {{authorized_officer_full}}, आवेदक कंपनी/संस्था का अधिकृत अधिकारी के तौर पर, शपथ लेता हूँ और गंभीरता से पुष्टि करता हूँ कि ऊपर दिए गए पैराग्राफ में लिखी बातें मुझे ऑफिस के रिकॉर्ड से मिली जानकारी पर आधारित हैं। ये रिकॉर्ड सामान्य कामकाज के दौरान रखे जाते हैं और मेरी जानकारी के अनुसार ये सच और सही हैं। इसलिए, आज दिनांक को इसकी पुष्टि की गई और हस्ताक्षर किए गए। मैं शपथकर्ता को जानता और पहचानता हूँ।

[RIGHT] **शपथकर्ता**

---PAGEBREAK---

**सेवामें,**

[CENTER] **{{court_heading}}**
[CENTER] **प्रकरण संख्या— {{case_number}}**

[CENTER] **{{applicant_name}}**

{{applicant_description}}

[RIGHT] **—प्रार्थी**

[CENTER] **बनाम**

{{respondents_numbered_block}}

[RIGHT] **—अप्रार्थीगण**

### प्रार्थना पत्र अंतर्गत धारा–14 वित्तिय आस्तियों का प्रतिभूतिकरण और पुर्नगठन और प्रतिभूति हित प्रवर्तन अधिनियम 2002 के समर्थन में शपथ पत्र

महोदय जी,

मैं {{authorized_officer_name}}, उम्र {{authorized_officer_age}}, पेशा:— नौकरी, प्रार्थी संस्था **{{applicant_name}}** का प्राधिकृत अधिकारी के तौर पर, मैं शपथपूर्वक कथन करता हूँ कि:—

1. मैं शपथपूर्वक कथन करता हूँ कि संलग्न प्रार्थना पत्र में अंकित समस्त कथन व तथ्य मेरी निजी जानकारी में, बैंक/संस्था रिकॉर्ड में उपलब्ध दस्तावेजों व सूचनाओं के अनुसार व प्राप्त विधिक राय के अनुसार सही एवं सत्य हैं। मेरा माननीय न्यायालय से यह भी निवेदन है कि संलग्न प्रार्थना पत्र के कथनों को इस शपथपत्र का भाग मानकर पढ़ा व समझा जावें।

2. मैं शपथपूर्वक कथन करता हूँ कि उक्त खाते में वसूली से संबंधित अन्य किसी भी न्यायालय द्वारा स्टे नहीं है।

3. मैं शपथपूर्वक कथन करता हूँ कि प्रार्थी **{{applicant_name}}** विधिवत निगमित एवं पंजीकृत वित्तीय संस्था/कंपनी है।

4. {{assignment_paragraph_affidavit}}

5. मैं शपथपूर्वक कथन करता हूँ कि संस्था द्वारा अप्रार्थीगण को दिनांक **{{sanction_date}}** को स्वीकृत वित्तिय सहायता **{{sanction_amount_display}}** का ऋण दिया, जिसका ऋण खाता संख्या– **{{loan_account_no}}** व कुल दावा **{{total_claim_display}}** दिनांक {{claim_cutoff_date}} तक व दिनांक {{interest_from_date}} से आगे की बकाया राशि मय ब्याज व खर्चों का पूर्ण भुगतान करने के लिये अप्रार्थीगण जिम्मेदार हैं व उक्त ऋण के बदले अप्रार्थीगण ने अपने स्वामित्व वाली संपत्ति को गिरवी रखा है। जिसका विवरण निम्न प्रकार है:—

#### —:बंधक सम्पति का विवरण :—

| S NO. | IMMOVABLE PROPERTY | TITLE HOLDER |
| :--- | :--- | :--- |
| 1. | Mortgage Property Details<br>{{property_details}}<br>**BOUNDARIES AS FOLLOWS:-**<br>EAST: {{boundary_east}}<br>WEST: {{boundary_west}}<br>NORTH: {{boundary_north}}<br>SOUTH: {{boundary_south}} | {{property_owner}} |

6. मैं शपथपूर्वक कथन करता हूँ कि ऋण लेने वाले ने अपनी सम्पति पर प्रतिभूति हित सर्जित किया है जो सम्पति {{property_details}} में स्थित है। संस्था की ऐसी सम्पति पर विधि मान्य और अस्तित्वशील प्रतिभूति हित हैं तथा संस्था का दावा परिसीमा की अवधि के भीतर है।

7. मैं शपथपूर्वक कथन करता हूँ कि **{{lender_for_sanction}}** ने उधार लेने वाले को प्रॉपर्टी के बदले लोन दिया था, और अप्रार्थीगण ने भुगतान की गारंटी दी थी। स्वीकृत ऋण की कुल राशि **{{sanction_amount_display}}** है व उक्त एक्ट की धारा–14 के तहत दाखिल करने की दिनांक पर प्रार्थी का कुल दावा **{{total_claim_display}}** दिनांक {{claim_cutoff_date}} तक व दिनांक {{interest_from_date}} से आगे की बकाया राशि मय ब्याज व खर्चों का पूर्ण भुगतान करने के लिये अप्रार्थीगण जिम्मेदार हैं।

8. मैं शपथपूर्वक कथन करता हूँ कि अप्रार्थीगण ने {{mortgage_date}} को रजिस्टर्ड मॉर्गेज डीड/दस्तावेज़ के जरिए **{{lender_for_sanction}}** के पक्ष में उक्त संपत्ति को गिरवी रखी थी तथा समय–समय पर लोन एग्रीमेंट, प्रॉमिसरी नोट, गारंटी एग्रीमेंट आदि निष्पादित किए गए थे। उक्त दस्तावेजों के आधार पर आवेदक का उक्त संपत्ति पर वैध और मौजूदा सिक्योरिटी इंटरेस्ट है और आवेदक का दावा लिमिटेशन पीरियड के भीतर है।

9. मैं शपथपूर्वक कथन करता हूँ कि अप्रार्थीगण ने उक्त संपत्ति पर प्रतिभूति हित (सिक्योरिटी इंटरेस्ट) बनाया है, जिसका विवरण ऊपर दिया गया है और मॉर्गेज (बंधक) के सबूत वाले दस्तावेज़ मुख्य आवेदन के साथ संलग्न हैं।

10. मैं शपथपूर्वक कथन करता हूँ कि अप्रार्थीगण देय राशि चुकाने में पूरी तरह से चूक की और इसके बाद, भारतीय रिजर्व बैंक के निर्देशों के अनुसार, **{{npa_date}}** को उनके लोन अकाउंट को "नॉन–परफॉर्मिंग एसेट" (NPA) के रूप में वर्गीकृत किया गया। उक्त चूक को देखते हुए, प्रार्थी ने अप्रार्थीगण को **{{sec_13_2_date}}** को SARFAESI अधिनियम 2002 की धारा 13(2) के तहत डिमांड नोटिस जारी किया, जिसमें उनसे दिनांक {{claim_cutoff_date}} तक कुल बकाया राशि **{{total_claim_display}}** व साठ दिनों के भीतर वसूली होने तक भविष्य के ब्याज सहित भुगतान करने के लिए कहा गया। उक्त नोटिस अप्रार्थीगण, सह–उधारकर्ता और गारंटर सभी को विधिवत रूप से भेजा गया था।

11. मैं शपथपूर्वक कथन करता हूँ कि ऋण लेने वाले ने उपरोक्त प्रार्थना पत्र के पैरा संख्या–4 में विनिर्दिष्ट सम्पति पर प्रतिभूति हित सृजित किया है।

12. मैं शपथपूर्वक कथन करता हूँ कि वित्तिय सहायता के प्रतिसंदाय में ऐसे व्यतिक्रम के परिणाम स्वरूप उधार लेने वाले के खातों को दिनांक **{{npa_date}}** को एनपीए गैर–निष्पादित संपत्ति / अक्रियान्वित आस्ति के रूप में वर्गीकृत किया गया है।

13. मैं शपथपूर्वक कथन करता हूँ कि धारा–13 की उपधारा (2) के उपबंधों के द्वारा यथा अपेक्षित समय सीमा 60 दिन की अवधि खत्म होने एवं अप्रार्थीगण द्वारा तय समय में देनदारियों को पूरा न करने के बाद प्रार्थी ने उक्त एक्ट की धारा–13(4) के तहत प्रतिभूति हित (प्रवर्तन) नियम, 2002 के नियम–8 के तहत "पजेशन नोटिस" जारी करके प्रतिभूत आस्ति का सांकेतिक कब्जा ले लिया है। दिनांक **{{sec_13_4_date}}** को यह पजेशन नोटिस प्रतिभूत आस्ति पर ठीक से लगाया गया था और उक्त एक्ट के तहत बने हुए नियमों का पालन करते हुए दो प्रमुख अखबारों में भी छापा गया। पजेशन नोटिस मिलने के बावजूद अप्रार्थीगण प्रतिभूत आस्ति का शांतिपूर्ण फिजिकल कब्जा प्रार्थी को सौंपने में नाकाम रहे, साथ ही कब्जा लेने में व्यवधान उत्पन्न कर रहे हैं। इसलिए प्रार्थी द्वारा SARFAESI ACT की धारा–14 के तहत माननीय न्यायालय में प्रार्थना पत्र प्रस्तुत किया गया है।

14. मैं शपथपूर्वक कथन करता हूँ कि इस अधिनियम के उपबंधों और उनके अधीन बनाये गये नियमों की पालना की गयी है। इन हालात में, प्रार्थी के पक्ष में बनाई गई प्रतिभूति से वसूली करने के लिए उस प्रॉपर्टी का कब्ज़ा लेना ज़रूरी है, ताकि उसकी नीलामी की जा सके।

15. मैं शपथपूर्वक कथन करता हूँ कि अप्रार्थीगण को उक्त ऋण देते समय गिरवी रखी गई संपत्ति में कोई किरायेदार नहीं था। प्रार्थी उक्त संपत्ति का कब्ज़ा लेने के लिए आवश्यक कोई भी खर्च उठाने को तैयार है।

16. मैं शपथपूर्वक कथन करता हूँ कि आज की तारीख़ तक प्रतिभूत आस्ति के संबंध में किसी भी अदालत, ट्रिब्यूनल या सक्षम अधिकारी के पास कोई मामला लंबित नहीं है और न ही किसी अदालत या ट्रिब्यूनल में इस संपत्ति के संबंध में कोई दावा पेश किया है। साथ ही, मैं यह भी घोषित करता हूँ कि इस प्रतिभूत आस्ति के ख़िलाफ़ चीफ़ मेट्रोपॉलिटन मजिस्ट्रेट या ज़िला मजिस्ट्रेट का कोई स्टे (रोक) या निषेधाज्ञा आदेश लागू नहीं है। इसके अलावा, मैं शपथपूर्वक कथन करता हूँ कि उक्त अधिनियम की धारा–14 के तहत माननीय न्यायालय द्वारा पारित आदेश को लागू करने में किसी भी प्रकार की कानूनी बाधा नहीं है।

17. मैं शपथपूर्वक कथन करता हूँ कि इस अधिनियम के उपबंधों और उनके अधीन बनाये गये नियमों की पालना की गयी है।

**स्थान —** {{place}}
**दिनांक—** {{physical_date}}
[RIGHT] **हस्ताक्षर शपथकर्ता**

---PAGEBREAK---

### सत्यापन

मैं उपरोक्त शपथकर्ता सत्यापित करता हूं कि उक्त शपथ पत्र की कलम संख्या–1 से अंत तक में वर्णित कथन मेरी निजी जानकारी के अनुसार सही व सत्य हैं।

**स्थान —** {{place}}
**दिनांक—** {{physical_date}}
[RIGHT] **हस्ताक्षर शपथकर्ता**

---PAGEBREAK---

**सेवामें,**

[CENTER] **{{court_heading}}**

[CENTER] **{{applicant_name}}**
[RIGHT] **—प्रार्थी**

[CENTER] **बनाम**

{{respondents_numbered_block}}

[RIGHT] **—अप्रार्थीगण**

### विषय – दस्तावेज सूची

| स.न. | ब्यौरा | प्रदर्श |
| :--- | :--- | :--- |
| 1. | प्राधिकारी पत्र | पी–1 |
| 2. | मंजूरी पत्र (दिनांक {{sanction_date}}) | पी–2 |
| 3. | ऋण अनुबंध | पी–3 |
| 4. | ऋण प्रसंविदा | पी–4 |
| 5. | RPAD और ट्रैक रिपोर्ट के साथ 13(2) का नोटिस | पी–5 |
| 6. | RPAD और अखबार के प्रकाशन के साथ 13(4) नोटिस और पंचनामा | पी–6 |
| 7. | खाता विवरण | पी–7 |
| 8. | समनुदेशन करार (यदि लागू हो) | पी–8 |
| 9. | सम्पत्ति स्वामित्व दस्तावेज़ | पी–9 |
| 10. | RBI / पंजीकरण प्रमाण पत्र | पी–10 |

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
"""

LEGAL_NOTICE_TEMPLATE = """[CENTER] **पंजीकृत डाक / ए.डी. / ई-मेल द्वारा विधिक सूचना (LEGAL NOTICE)**

**संदर्भ संख्या:** {{loan_account_no}}
**दिनांक:** {{physical_date}}

**प्रति,**
{{respondents_numbered_block}}

**विषय:—** {{subject}}

महोदय/महोदया,

मेरे पक्षकार **{{applicant_name}}** (पता: {{applicant_address}}) के निर्देशानुसार एवं उनकी ओर से आपको निम्नलिखित विधिक सूचना प्रेषित की जाती है:—

1. यह कि आपने मेरे पक्षकार / ऋणदाता **{{lender_for_sanction}}** से ऋण/वित्तीय सहायता (खाता/संदर्भ संख्या: **{{loan_account_no}}**, दिनांक **{{sanction_date}}**, स्वीकृत राशि **{{sanction_amount_display}}**) प्राप्त की थी एवं निष्पादित अनुबंध की शर्तों का पालन करने का वचन दिया था।

2. यह कि तथ्यों एवं अभिलेखानुसार: {{facts_summary}}

3. यह कि अनुबंध के उपरांत भी आपके द्वारा देय राशि **{{total_claim_display}}** (दिनांक {{claim_cutoff_date}} तक) का नियमित भुगतान नहीं किया गया है तथा खाते में चूक की गई है।

4. यह कि प्रतिभूति के रूप में वर्णित सम्पत्ति: {{property_details}} (स्वत्वाधिकारी: {{property_owner}})।

5. अतः इस विधिक सूचना के माध्यम से आपको सूचित किया जाता है कि आप इस सूचना की प्राप्ति के **15 / 30 दिनों** के भीतर बकाया राशि **{{total_claim_display}}** मय ब्याज एवं विधिक खर्चों का भुगतान मेरे पक्षकार को कर दें, अथवा {{relief_sought}}। अन्यथा मेरे पक्षकार आपके विरुद्ध सक्षम न्यायालय में विधिक कार्यवाही करने हेतु स्वतंत्र होंगे, जिसका समस्त हर्जा-खर्चा आपका होगा।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **{{advocate_name}}**\n[RIGHT] **अधिवक्ता (पक्षकार की ओर से)**
"""

AFFIDAVIT_TEMPLATE = """[CENTER] **{{court_heading}}**
[CENTER] **प्रकरण संख्या— {{case_number}}**

[CENTER] **{{applicant_name}}**
[RIGHT] **—प्रार्थी / वादी**

[CENTER] **बनाम**

{{respondents_numbered_block}}
[RIGHT] **—अप्रार्थी / प्रतिवादीगण**

### शपथ-पत्र (AFFIDAVIT)

मैं **{{client_name}}** {{client_relation}}, निवासी– {{client_address}}, शपथपूर्वक कथन करता/करती हूँ कि:—

1. यह कि मैं उपरोक्त प्रकरण में प्रार्थी/शपथकर्ता हूँ और अभिलेखों एवं व्यक्तिगत जानकारी के आधार पर प्रकरण के समस्त तथ्यों से पूर्णतः भलीभांति परिचित हूँ।

2. यह कि प्रकरण से संबंधित मुख्य तथ्य निम्नानुसार हैं:—
{{facts_summary}}

3. यह कि ऋण/संदर्भ संख्या **{{loan_account_no}}** एवं संबंधित सम्पत्ति/दस्तावेज़ विवरण ({{property_details}}) अभिलेखानुसार सत्य व सही हैं।

4. यह कि वांछित अनुतोष निम्नानुसार है: {{relief_sought}}

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर शपथकर्ता**

### सत्यापन (VERIFICATION)

मैं उपरोक्त शपथकर्ता सत्यापित करता/करती हूँ कि इस शपथ-पत्र की कलम संख्या 1 से 4 में वर्णित समस्त कथन मेरी निजी जानकारी एवं विश्वास के अनुसार सत्य व सही हैं। इसमें कोई तथ्य छिपाया नहीं गया है।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर शपथकर्ता**
"""

COURT_APPLICATION_TEMPLATE = """**सेवामें,**

[CENTER] **{{court_heading}}**
[CENTER] **प्रकरण संख्या— {{case_number}}**

[CENTER] **{{applicant_name}}**
[RIGHT] **—प्रार्थी**

[CENTER] **बनाम**

{{respondents_numbered_block}}
[RIGHT] **—अप्रार्थीगण**

### {{subject}}

महोदय,

प्रार्थी की ओर से विनम्र निवेदन हैं कि:—

1. यह कि प्रार्थी/पक्षीकार का नाम व पता {{applicant_name}}, {{applicant_address}} है तथा प्रकरण संख्या/संदर्भ **{{loan_account_no}}** से संबंधित है।

2. यह कि प्रकरण के संक्षिप्त तथ्य इस प्रकार हैं:—
{{facts_summary}}

3. यह कि संबंधित सम्पत्ति / विषय वस्तु का विवरण: {{property_details}}।

4. यह कि न्यायहित में यह आवश्यक है कि प्रार्थी को वांछित अनुतोष प्रदान किया जावे।

#### प्रार्थना:—

अतः माननीय न्यायालय से विनम्र प्रार्थना है कि कृपया:—
{{relief_sought}}

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **प्रार्थी / अधिवक्ता ({{advocate_name}})**

### सत्यापन

मैं, {{authorized_officer_name}} / {{client_name}}, सत्यापित करता हूँ कि उपरोक्त प्रार्थना पत्र के पैरा 1 से 4 में वर्णित तथ्य मेरी जानकारी एवं अभिलेखानुसार सत्य व सही हैं।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर**
"""

LOAN_RECOVERY_TEMPLATE = """**सेवामें,**

[CENTER] **{{court_heading}}**
[CENTER] **प्रकरण संख्या— {{case_number}}**

[CENTER] **{{applicant_name}}**
{{applicant_description}}
[RIGHT] **—वादी / प्रार्थी**

[CENTER] **बनाम**

{{respondents_numbered_block}}
[RIGHT] **—प्रतिवादी / अप्रार्थीगण**

### ऋण वसूली प्रार्थना पत्र / वाद पत्र (LOAN RECOVERY APPLICATION)

महोदय जी,

वादी/प्रार्थी की ओर से निवेदन हैं कि:—

1. यह कि वादी/प्रार्थी **{{applicant_name}}** एक विधिवत निगमित वित्तीय संस्था है एवं प्राधिकृत अधिकारी {{authorized_officer_full}} वाद दायर करने हेतु अधिकृत हैं।

2. यह कि प्रतिवादीगण ने ऋण खाता संख्या **{{loan_account_no}}** के अंतर्गत दिनांक **{{sanction_date}}** को **{{sanction_amount_display}}** का ऋण (श्रेणी: {{loan_product}}) प्राप्त किया था।

3. यह कि ऋण की सुरक्षा हेतु प्रतिवादीगण ने अचल सम्पत्ति {{property_details}} (स्वामी: {{property_owner}}) व गारण्टी दस्तावेज़ निष्पादित किए।

4. यह कि प्रतिवादीगण किश्तों के भुगतान में व्यतिक्रमी रहे तथा दिनांक **{{npa_date}}** को खाता एन.पी.ए. घोषित हुआ। दिनांक {{claim_cutoff_date}} तक कुल बकाया दावा राशि **{{total_claim_display}}** है।

5. यह कि दिनांक **{{sec_13_2_date}}** को विधिक मांग नोटिस जारी किया गया, फिर भी भुगतान नहीं किया गया।

#### प्रार्थना:—

अतः माननीय न्यायालय से प्रार्थना है कि प्रतिवादीगण के विरुद्ध **{{total_claim_display}}** मय भावी ब्याज दिनांक {{interest_from_date}} से वसूली का आदेश/डिक्री मय खर्चा पारित करने की कृपा करावें।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर प्रार्थी / अधिवक्ता ({{advocate_name}})**

### सत्यापन

मैं {{authorized_officer_name}} सत्यापित करता हूँ कि उपरोक्त वाद/प्रार्थना पत्र के तथ्य संस्था के अभिलेखानुसार सत्य व सही हैं।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **हस्ताक्षर**
"""

AGREEMENT_TEMPLATE = """[CENTER] **इकरारनामा / वचन-पत्र (AGREEMENT / UNDERTAKING)**

यह इकरारनामा/वचन-पत्र आज दिनांक {{physical_date}} को स्थान {{place}} पर निम्नलिखित पक्षकारों के मध्य निष्पादित किया जाता है:—

**प्रथम पक्ष:** **{{applicant_name}}**, पता: {{applicant_address}}

**द्वितीय पक्ष:** **{{client_name}}** {{client_relation}}, निवासी– {{client_address}}

**विषय:** {{subject}}

जबकि द्वितीय पक्ष ने ऋण/व्यवहार संदर्भ संख्या **{{loan_account_no}}** (दिनांक {{sanction_date}}, राशि {{sanction_amount_display}}) के संबंध में निम्नलिखित शर्तों को स्वीकार किया है:—

1. {{facts_summary}}

2. संबंधित सम्पत्ति / विषय वस्तु: {{property_details}}

3. वचन एवं दायित्व: {{relief_sought}}

अतः दोनों पक्षों ने बिना किसी दबाव के सोच-समझकर यह इकरारनामा निष्पादित कर हस्ताक्षर किए हैं।

**प्रथम पक्ष हस्ताक्षर:** ____________________        **द्वितीय पक्ष हस्ताक्षर:** ____________________

**गवाह 1:** ____________________                  **गवाह 2:** ____________________
"""

COMPLAINT_TEMPLATE = """**सेवामें,**

[CENTER] **{{court_heading}}**
[CENTER] **{{police_station}}**

**विषय:—** {{subject}}

महोदय,

निवेदन है कि प्रार्थी **{{client_name}}** {{client_relation}}, निवासी– {{client_address}} (अथवा **{{applicant_name}}**, पता: {{applicant_address}}) निम्नलिखित परिवाद/अभ्यावेदन प्रस्तुत करता है:—

1. **विपक्षी/अप्रार्थी विवरण:**
{{respondents_numbered_block}}

2. **घटना एवं तथ्य:**
{{facts_summary}}

3. **संदर्भ एवं सम्पत्ति विवरण (यदि लागू हो):** ऋण/खाता संख्या {{loan_account_no}}, सम्पत्ति: {{property_details}}।

4. **प्रार्थना / अनुरोध:**
अतः श्रीमान् से निवेदन है कि उपरोक्त तथ्यों पर संज्ञान लेकर उचित विधिक कार्रवाई करते हुए {{relief_sought}} प्रदान करने की कृपा करें।

**स्थान:—** {{place}}
**दिनांक:—** {{physical_date}}
[RIGHT] **प्रार्थी हस्ताक्षर**
"""

SANCTION_LETTER_TEMPLATE = """[CENTER] **{{applicant_name}}**
[CENTER] {{applicant_address}}

# Sanction Letter (मंजूरी पत्र)

| Field | Details |
| :--- | :--- |
| **Date / तारीख** | {{sanction_date}} |
| **Loan Application Number / ऋण आवेदन संख्या** | {{loan_account_no}} |
| **Details of the Borrower / ग्रहीता का विवरण** | {{borrowers_table_block}} |
| **Details of the Guarantor / गारंटर का विवरण** | {{guarantor_block}} |
| **Details of Lender / ऋणदाता का विवरण** | **{{applicant_name}}** — {{applicant_address}} |

### Terms and Conditions of the Loan (ऋण के नियम एवं शर्तें)

| Term | Particulars |
| :--- | :--- |
| **Loan Category (Product)** | {{loan_product}} |
| **Purpose of Facility** | {{loan_purpose}} |
| **Loan Sanction Amount in INR** | {{sanction_amount_display}} |
| **Security Details / संपत्ति विवरण** | **Property Owner:** {{property_owner}}<br>{{property_details}} |

---PAGEBREAK---

### Acceptance & Execution

**Borrower / Co-Borrowers:** ____________________________

**Guarantor:** ____________________________

**For {{applicant_name}} (Authorized Signatory):** ____________________________

**Place:** {{place}} &nbsp;&nbsp;&nbsp;&nbsp; **Date:** {{physical_date}}
"""

BUILTIN_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "builtin_sarfaesi_14",
        "name": "SARFAESI Sec. 14 Application (17-Page Court Format)",
        "doc_type": "sarfaesi_14",
        "source_filename": "Built-in CFM-ARC 17-Page Placeholder Template",
        "is_builtin": True,
        "body_markdown": SARFAESI_14_TEMPLATE,
    },
    {
        "id": "builtin_legal_notice",
        "name": "Legal Notice / Reply (Standard Court Format)",
        "doc_type": "legal_notice",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": LEGAL_NOTICE_TEMPLATE,
    },
    {
        "id": "builtin_affidavit",
        "name": "Affidavit & Verification (Standard Format)",
        "doc_type": "affidavit",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": AFFIDAVIT_TEMPLATE,
    },
    {
        "id": "builtin_court_application",
        "name": "Civil / Criminal Court Application (Standard Format)",
        "doc_type": "court_application",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": COURT_APPLICATION_TEMPLATE,
    },
    {
        "id": "builtin_loan_recovery",
        "name": "Loan Recovery Application (Standard Format)",
        "doc_type": "loan_recovery",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": LOAN_RECOVERY_TEMPLATE,
    },
    {
        "id": "builtin_agreement",
        "name": "Agreement / Undertaking (Standard Format)",
        "doc_type": "agreement",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": AGREEMENT_TEMPLATE,
    },
    {
        "id": "builtin_complaint",
        "name": "Complaint / Representation (Standard Format)",
        "doc_type": "complaint",
        "source_filename": "Built-in Template",
        "is_builtin": True,
        "body_markdown": COMPLAINT_TEMPLATE,
    },
    {
        "id": "builtin_sanction_letter",
        "name": "Sanction Letter Reference Template (Bilingual)",
        "doc_type": "sanction_letter",
        "source_filename": "Built-in Sanction Letter Reference Template",
        "is_builtin": True,
        "body_markdown": SANCTION_LETTER_TEMPLATE,
    },
]


def _load_custom_templates() -> List[Dict[str, Any]]:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    if not CUSTOM_TEMPLATES_FILE.exists():
        return []
    try:
        data = json.loads(CUSTOM_TEMPLATES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_custom_templates(items: List[Dict[str, Any]]) -> None:
    TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)
    CUSTOM_TEMPLATES_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def list_templates() -> List[Dict[str, Any]]:
    """Return built-in + user-uploaded reusable templates (metadata + body)."""
    return BUILTIN_TEMPLATES + _load_custom_templates()


def get_template(template_id: str) -> Optional[Dict[str, Any]]:
    for tpl in list_templates():
        if tpl["id"] == template_id:
            return tpl
    return None


def get_default_template_for_type(doc_type: str) -> Dict[str, Any]:
    for tpl in BUILTIN_TEMPLATES:
        if tpl["doc_type"] == doc_type:
            return tpl
    return BUILTIN_TEMPLATES[0]


def parameterize_uploaded_template(raw_text: str) -> Dict[str, Any]:
    """Convert an uploaded PDF/DOCX text into a reusable template by replacing
    sample client-specific identifiers (loan numbers, dates, amounts, mobile numbers,
    case numbers) with {{placeholder}} tags while keeping all legal wording intact.
    """
    text = raw_text.replace("\r\n", "\n")
    stripped_items: List[str] = []

    # 1. Strip page headers like "--- Page 1 (text) ---" from extractor output into pagebreaks
    text = re.sub(r"\n?--- Page \d+ \([^)]+\) ---\n", "\n---PAGEBREAK---\n", text)
    if text.lstrip().startswith("---PAGEBREAK---"):
        text = text.lstrip()[len("---PAGEBREAK---"):].lstrip()

    # 2. Replace sample loan / application numbers (e.g., LAP-ALW-348, LAW-ALW-061, LAP ALW 061)
    loan_matches = set(re.findall(r"\b(?:LAP|LAW|LN|LOAN)[-–\s]?[A-Z]{2,6}[-–\s]?\d{2,6}\b", text))
    if loan_matches:
        for lm in loan_matches:
            text = text.replace(lm, "{{loan_account_no}}")
        stripped_items.append(f"Loan No(s): {', '.join(sorted(loan_matches))} -> {{{{loan_account_no}}}}")

    # 3. Replace explicit dates DD/MM/YYYY or DD-MM-YYYY (preserve 16.08.2016 Gazette statutory date!)
    def _replace_date(m: re.Match) -> str:
        d = m.group(0)
        if d in ("16.08.2016", "16/08/2016", "16-08-2016"):
            return d
        return "{{date_placeholder}}"

    date_hits = set(re.findall(r"\b\d{2}[/-]\d{2}[/-]\d{4}\b", text))
    if date_hits:
        text = re.sub(r"\b\d{2}[/-]\d{2}[/-]\d{4}\b", _replace_date, text)
        stripped_items.append(f"Sample Dates ({len(date_hits)} unique) -> {{{{date_placeholder}}}}")

    # 4. Replace Indian currency amounts like 2,60,482/- or ₹4,00,000/-
    amt_hits = set(re.findall(r"(?:₹|Rs\.?|RS\.?)?\s*\d{1,3}(?:,\d{2,3})+(?:/-)?", text))
    if amt_hits:
        for amt in sorted(amt_hits, key=len, reverse=True):
            text = text.replace(amt, "{{amount_placeholder}}")
        stripped_items.append(f"Sample Amounts ({len(amt_hits)} unique) -> {{{{amount_placeholder}}}}")

    # 5. Replace 10-digit Indian mobile numbers
    mob_hits = set(re.findall(r"(?:\+91[\s-]?)?[6-9]\d{9}\b", text))
    if mob_hits:
        for mb in mob_hits:
            text = text.replace(mb, "{{client_mobile}}")
        stripped_items.append(f"Mobile Numbers ({len(mob_hits)}) -> {{{{client_mobile}}}}")

    # 6. Replace blank physical dates like / /2026 -> {{physical_date}}
    text = re.sub(r"(?:/\s*/\s*20\d{0,2}|____\s*/\s*____\s*/\s*20\d{0,2})", "{{physical_date}}", text)

    # 7. Replace case numbers like प्रकरण संख्या— 12/2025 or प्रकरण संख्या— /2026
    text = re.sub(r"(प्रकरण\s*संख्या[—:\-\s]*)[A-Za-z0-9_]*\s*/\s*20\d{0,2}", r"\1{{case_number}}", text)

    # 8. Replace labeled borrower / guarantor / lender lines in uploaded sample templates
    text = re.sub(
        r"(बैंक\s*(?:/\s*संस्था\s*)?का\s*नाम\s*\|\s*)([^\n|]+)",
        r"\1{{applicant_name}}",
        text,
    )
    text = re.sub(
        r"(ऋणी\s*का\s*नाम\s*व\s*पता\s*\|\s*)([^\n|]+)",
        r"\1{{borrowers_table_block}}",
        text,
    )
    text = re.sub(
        r"(ऋणी\s*[:\-–]\s*)([^\n]+)",
        r"\1{{client_name}} — {{client_address}}",
        text,
    )

    placeholders_found = sorted(set(re.findall(r"\{\{([a-z0-9_]+)\}\}", text)))
    return {
        "body_markdown": text.strip(),
        "placeholders": placeholders_found,
        "anonymized_items": stripped_items,
    }


def save_uploaded_template(
    name: str,
    doc_type: str,
    source_filename: str,
    raw_text: str,
    detected_krutidev: bool = False,
) -> Dict[str, Any]:
    """Parameterize and save an uploaded document as a reusable template."""
    param = parameterize_uploaded_template(raw_text)
    tpl = {
        "id": f"tpl_{uuid.uuid4().hex[:8]}",
        "name": name.strip() or Path(source_filename).stem,
        "doc_type": doc_type or "sarfaesi_14",
        "source_filename": source_filename,
        "is_builtin": False,
        "detected_krutidev": detected_krutidev,
        "placeholders": param["placeholders"],
        "anonymized_items": param["anonymized_items"],
        "body_markdown": param["body_markdown"],
    }
    items = _load_custom_templates()
    items.append(tpl)
    _save_custom_templates(items)
    return tpl


def delete_custom_template(template_id: str) -> bool:
    items = _load_custom_templates()
    new_items = [t for t in items if t["id"] != template_id]
    if len(new_items) == len(items):
        return False
    _save_custom_templates(new_items)
    return True
