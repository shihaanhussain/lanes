"use strict";
(() => {
  // Curated rules only. All matches are against the original UTF-16 text.
  const spelling = new Map(Object.entries({
    absense:"absence", accomodate:"accommodate", accomodation:"accommodation", acheive:"achieve",
    acheivement:"achievement", adn:"and", adress:"address", agian:"again", alot:"a lot",
    apparant:"apparent", arguement:"argument", arguements:"arguments", basicly:"basically",
    becasue:"because", becuase:"because", begining:"beginning", beleive:"believe",
    beleived:"believed", breif:"brief", buisness:"business", buisnesses:"businesses",
    comming:"coming", coudl:"could", definately:"definitely", definetly:"definitely",
    dissapointed:"disappointed", documment:"document", embarassed:"embarrassed",
    embarassing:"embarrassing", enviroment:"environment", enviromental:"environmental",
    equiptment:"equipment", excelent:"excellent", exmaple:"example", experiance:"experience",
    freind:"friend", goverment:"government", grammer:"grammar", happend:"happened", hte:"the",
    immediatly:"immediately", independant:"independent", knowlege:"knowledge", langauge:"language",
    maintainance:"maintenance", managment:"management", mesage:"message", mispelled:"misspelled",
    neccesary:"necessary", neccessary:"necessary", necesary:"necessary", occured:"occurred",
    occurence:"occurrence", oportunity:"opportunity", persistant:"persistent", plese:"please",
    possable:"possible", prefered:"preferred", priviledge:"privilege", proccess:"process",
    profesional:"professional", realy:"really", reccomend:"recommend", recieve:"receive",
    recieved:"received", recieveing:"receiving", recieving:"receiving", recomend:"recommend",
    refered:"referred", relevent:"relevant", remeber:"remember", responsability:"responsibility",
    resposible:"responsible", seperate:"separate", seperately:"separately", shoudl:"should",
    sincerly:"sincerely", speach:"speech", succesful:"successful", successfull:"successful",
    sucess:"success", sucessful:"successful", sucessfully:"successfully", supose:"suppose",
    taht:"that", teh:"the", thier:"their", thsi:"this", tommorow:"tomorrow", tommorrow:"tomorrow",
    tomorow:"tomorrow", tounge:"tongue", truely:"truly", unfortunatly:"unfortunately",
    untill:"until", usefull:"useful", vaccuum:"vacuum", wierd:"weird", wiht:"with", woudl:"would",
    writen:"written", writter:"writer", writting:"writing", yesturday:"yesterday",
    dont:"don't", isnt:"isn't", arent:"aren't", couldnt:"couldn't", wouldnt:"wouldn't",
    didnt:"didn't", wasnt:"wasn't", hasnt:"hasn't", havent:"haven't",
    doesnt:"doesn't", shouldnt:"shouldn't", im:"I'm", ive:"I've", theyre:"they're", youre:"you're"
  }));
  // Match writing_style.py. Avoid proper names, sense-dependent variants and -ize/-ise.
  const regions = {us:new Map(), gb:new Map()};
  for (const [stem,endings] of [
    ["col",["","s","ed","ing","ful","less"]],
    ["fav",["","s","ed","ing","ite","ites","able"]],
    ["neighb",["","s","ing","hood","hoods"]],
    ["behavi",["","s","al"]],
    ["flav",["","s","ed","ing"]],
    ["od",["","s","less"]],
    ["hum",["","s","less"]],
    ["hon",["","s","ed","ing","able"]],
    ["lab",["","s","ed","ing","er","ers"]],
    ["harb",["","s","ed","ing"]],
    ["rum",["","s","ed"]],
    ["discol",["","s","ed","ing"]]
  ]) {
    for (const ending of endings) {
      const us=stem+"or"+ending, gb=stem+"our"+ending;
      regions.us.set(gb,us);
      regions.gb.set(us,gb);
    }
  }
  for (const [gb,us] of [
    ["defence","defense"], ["defences","defenses"], ["defenceless","defenseless"],
    ["offence","offense"], ["offences","offenses"]
  ]) {
    regions.us.set(gb,us);
    regions.gb.set(us,gb);
  }
  // Python's \s includes NEL and the ASCII separators, and excludes BOM.
  const parkingEnd = /(?:[\p{White_Space}\x1c-\x1f]*(?:\.(?![\p{White_Space}\x1c-\x1f]*\.)|[!?;]|$)|[ \t]+(?:and|but|then)[ \t]+(?:continued|discussed|waited|walked)(?![\p{L}\p{M}\p{N}_'’-]))/iyu;
  const abbreviationEnd = /\b(?:[a-z]|mr|mrs|ms|dr|prof|sr|jr|st|inc|ltd|corp|co|llc|dept|assoc|bros|govt|etc|vs|nos?|fig|approx|e\.g|i\.e)\.$/i;
  const periodEndWords = new Set(("agreed arrived back changed clear complete done enough finished "+
    "here home late left match missing new now ready right soon thanks "+
    "there time today tomorrow well yesterday").split(" "));
  const layoutSpace = /[ \t\r\n\v\f\x1c-\x1e\x85\u2028\u2029]/;
  // Match writing_style._noun. Consult masked context only, never private spans.
  function noun(source,i,end,word,region) {
    const prefix=source.slice(Math.max(0,i-64),i);
    if ((word==="check" || word==="cheque") &&
        /(?<![\p{L}\p{M}\p{N}_'’-])(?:(?:cash|cashed|deposit|deposited|endorse|endorsed) +(?:a|the|my|your|our|this|that)|(?:pay|paid|paying) +by) +$/iu.test(prefix))
      return [region==="us"?"check":"cheque","a payment"];
    if ((word==="license" || word==="licence") &&
        /(?<![\p{L}\p{M}\p{N}_'’-])(?:driver['’]s|driving|fishing|hunting|software) +$/iu.test(prefix))
      return [region==="us"?"license":"licence","a permit or agreement"];
    if ((word==="curb" || word==="kerb") &&
        /(?<![\p{L}\p{M}\p{N}_'’-])(?:park|parked|parking)[ \t]+(?:at|by|beside|along)[ \t]+the[ \t]+$/iu.test(prefix)) {
      // A following noun can change the sense, even after an ellipsis.
      parkingEnd.lastIndex=end;
      if (parkingEnd.test(source)) return [region==="us" || region==="ca"?"curb":"kerb","the edge of a road"];
    }
    // "Summer tires me out" uses a verb, even after a possessive.
    if (/^tires?$/.test(word) && /^ +(?:me|us|you|him|her|them|everyone|anyone|people|out)\b/i.test(source.slice(end))) return null;
    if (/^t[iy]res?$/.test(word) &&
        (/(?<![\p{L}\p{M}\p{N}_'’-])(?:spare|flat|punctured|(?:my|your|our|their|these|those) +(?:winter|summer)) +$/iu.test(prefix) ||
         (!word.endsWith("s") && /^ +pressure(?![\p{L}\p{M}\p{N}_'’-])/iu.test(source.slice(end)))))
      return [(region==="us" || region==="ca"?"tire":"tyre")+(word.endsWith("s")?"s":""),"a vehicle part"];
    return null;
  }
  // Keep the local tone pairs aligned with writing_style.py. Avoid ambiguous
  // 'd and 's, which may expand to different words depending on the sentence.
  const formalPairs = Object.entries({
    "i'm":"I am", "we're":"we are", "they're":"they are", "you're":"you are",
    "i'll":"I will", "we'll":"we will", "you'll":"you will", "they'll":"they will",
    "he'll":"he will", "she'll":"she will", "it'll":"it will",
    "i've":"I have", "we've":"we have", "you've":"you have", "they've":"they have",
    "haven't":"have not", "hasn't":"has not", "hadn't":"had not",
    "wasn't":"was not", "weren't":"were not", "mustn't":"must not",
    "don't":"do not", "doesn't":"does not", "didn't":"did not", "can't":"cannot",
    "won't":"will not", "wouldn't":"would not", "couldn't":"could not",
    "shouldn't":"should not", "isn't":"is not", "aren't":"are not",
  });
  const casualPairs = formalPairs.map(([short,full])=>
    [full.toLowerCase(),short.startsWith("i'")?"I"+short.slice(1):short]);
  const style = {
    polish:[["make sure","ensure"],["a large number of","many"],["in regards to","regarding"],
      ["in order to","to"],["at this point in time","now"],["as per your request","as requested"]],
    formal:[["please let me know","please inform me"],["let me know","please inform me"],
      ["if you need help","if you require assistance"],["get in touch with","contact"],
      ["find out","determine"],...formalPairs],
    casual:[["please inform me","let me know"],["if you require assistance","if you need help"],
      ["do not hesitate to","feel free to"],["at your earliest convenience","when you can"],
      ["thank you","thanks"],["regarding","about"],["assist","help"],...casualPairs],
    shorten:[["in order to","to"],["due to the fact that","because"],["at the present time","now"],
      ["at this point in time","now"],["in the event that","if"],["a large number of","many"],
      ["for the purpose of","for"],["prior to","before"],["in spite of the fact that","although"],
      ["on a daily basis","daily"],["each and every","each"],["in the near future","soon"]]
  };
  const styles = new Map(Object.entries(style).map(([key,entries]) => {
    const map = new Map(entries);
    const edge="[\\p{L}\\p{M}\\p{N}_'’-]";
    const pattern = new RegExp("(?<!"+edge+")(?:" + entries.map(([from])=>
      from.replaceAll(" ","[ \\t]+").replaceAll("'","['’]") +
      (/(?: will| are| have)$/.test(from)?"(?![ \\t]+not\\b)":"")).join("|") + ")(?!"+edge+")","giu");
    return [key,{map,pattern}];
  }));

  // Mask with one sentinel per code unit. This also prevents matching across protected text.
  function mask(text,numericExclamations) {
    const hide = s=>s.replace(/[^\r\n\u2028\u2029]/g,"\0");
    return text
      .replace(/(?:\x60{3}|~{3})[\s\S]*?(?:\x60{3}|~{3}|$)/g,hide)
      .replace(/^.*(?:<\/?[a-zA-Z][^<>\r\n]*>).*$/gm,hide)
      .replace(/^(?: {4}|\t|[ \t]*(?:>|#include|\/\/|function\s|(?:const|let|var|def|class|import|return|export|async)\b(?=.*[;=(){}])\s)).*$/gm,hide)
      .replace(/\x60[^\x60]*\x60?|<[^<>\r\n]+>|(?<!\p{Nd})"\p{Nd}+"|(?<!\p{Nd})"(?:[^"\\]|\\.|(?<=\p{Nd})"(?=[ \t]+(?:screen|monitor|display|panel|tablet|laptop|TV)s?\b))*"?|“[^”]*”?|«[^»]*»?|(?<![\p{L}\p{M}\p{N}_])(?!'[0-9]{2}[sS]?(?![\p{L}\p{M}\p{N}_'’]))['‘](?:[^'’]|['’](?=[\p{L}\p{M}\p{N}_]))*['’]?/gu,hide)
      .replace(/\[[^\[\]\r\n]*\]\([^()\r\n]*\)/g,hide)
      .replace(/^.*(?:\b\w+\(|\]\().*$/gm,hide)
      .replace(/[^\s\x1c-\x1f\x85]+/gu,(token,start)=>{
        // Record only standalone numeric endings that survived quote and code masking.
        if (/^[0-9]+(?:[.\u2013-][0-9]+)?!$/.test(token)) numericExclamations.add(start+token.length);
        return /[@_#\/\\$]|\d|\w\.\w|:\/\//.test(token)?hide(token):token;
      });
  }

  function review(text, {spoken=false,action="review",region="keep"}={}) {
    if (typeof text !== "string" || !text || text.length > 65536) return [];
    const numericExclamations = new Set();
    const source = mask(text,numericExclamations), used = new Uint8Array(text.length), edits = [];
    function suggest(start,end,replacement,reason,category) {
      if (edits.length >= 500 || start >= end || text.slice(start,end) === replacement) return;
      for (let i=start;i<end;i++) if (used[i] || source[i]==="\0") return;
      used.fill(1,start,end);
      edits.push({start,end,original:text.slice(start,end),replacement,reason,category});
    }
    function scan(pattern,fn) {
      for (const match of source.matchAll(pattern)) {
        if (edits.length >= 500) break;
        fn(match,match.index,match.index+match[0].length);
      }
    }
    const openings=new Map();
    const capital = s=>s[0].toUpperCase()+s.slice(1);
    function beforeSpaces(i) {
      while (i>0 && (source[i-1]===" " || source[i-1]==="\t")) i--;
      return i;
    }
    function sentenceStart(i) {
      const j=beforeSpaces(i)-1;
      return openings.get(i)?.legacy || j<0 || /[\r\n!?]/.test(source[j]) || (source[j]==="." &&
        !/(?:\b(?:mr|dr|ms|mrs|prof|e\.g|i\.e)|\b[A-Z])\.$/i.test(source.slice(Math.max(0,j-6),j+1)));
    }
    function beforeLayoutSpace(i) {
      while (i>0 && layoutSpace.test(source[i-1])) i--;
      return i;
    }
    // Match writing_assistant._clear_sentence_end on masked draft context.
    function clearSentenceEnd(end) {
      const mark=source[end-1];
      if (mark!=="." && mark!=="!" && mark!=="?") return false;
      const wordEnd=end-1;
      let wordStart=wordEnd;
      while (wordStart>0 && /[A-Za-z]/.test(source[wordStart-1])) wordStart--;
      const word=source.slice(wordStart,wordEnd);
      if (word.length<2 || (wordStart>0 && !layoutSpace.test(source[wordStart-1]))) return false;
      if (mark==="." && !periodEndWords.has(word.toLowerCase())) return false;
      if (/^[a-z]+$/.test(word) || (mark==="?" && word==="OK")) return true;
      const lead=beforeLayoutSpace(wordStart);
      return /^[A-Z][a-z]+$/.test(word) && !/[\p{L}\p{N}_\0]$/u.test(source.slice(Math.max(0,lead-2),lead));
    }
    function fit(value,start,end) {
      const original=text.slice(start,end);
      if (original.length>1 && original===original.toUpperCase()) return value.toUpperCase();
      return /^[A-Z]/.test(original) || sentenceStart(start) ? capital(value) : value;
    }
    if (spoken === true) {
      scan(/(?<![\p{L}\p{N}_])(?:um+|uh+|erm+)\b,?[ \t]+/giu,(m,i,end)=>{
        if (/^[A-Z]{2}/.test(m[0])) return;
        if (!/[\p{L}\p{N}]/u.test(source[end] || "")) return;
        if (/\b(?:said|say|says|word|called|like)[ \t]+$/i.test(source.slice(Math.max(0,i-16),i))) return;
        openings.set(end,{start:i,legacy:sentenceStart(i)});
        if(i>0 && used[i-1]){
          suggest(i,end,"","Remove a spoken hesitation.","Filler");
          return;
        }
        suggest(source.slice(Math.max(0,i-2),i)===", " ? i-2 : i,end,
          source.slice(Math.max(0,i-2),i)===", " ? " " : "","Remove a spoken hesitation.","Filler");
      });
    }
    scan(/(?<![\p{L}\p{N}_])([a-z]+)(?:[ \t]+\1\b)+(?![\p{L}\p{M}\p{N}_'’-])/giu,(m,i,end)=>{
      if (!/^(?:the|teh|a|an|to|of|in|for|on|at|from|with|by|and|or|is|are|was|were|we|she|he|they|you|i|it)$/i.test(m[1])) return;
      const prefix=source.slice(Math.max(0,i-64),i);
      if((/^is$/i.test(m[1]) && /\bwhat\b[^.!?]*$/i.test(prefix)) ||
         (/^in$/i.test(m[1]) && /\b(?:turn|turned|hand|handed|check|checked|log|logged|sign|signed)\b[^.!?]*$/i.test(prefix)))return;
      const word=spelling.get(m[1].toLowerCase()) || m[1];
      suggest(i,end,fit(word,i,i+m[1].length),"Keep one copy of the repeated word.","Repetition");
    });
    const singular={do:"does",are:"is",am:"is",have:"has","don't":"doesn't",
      "aren't":"isn't","haven't":"hasn't"};
    const plural={is:"are",am:"are",was:"were",has:"have",does:"do","doesn't":"don't",
      "isn't":"aren't","wasn't":"weren't","hasn't":"haven't"};
    const past = {
      "went": "go", "ate": "eat", "came": "come", "wrote": "write",
      "took": "take", "made": "make", "bought": "buy", "knew": "know",
      "gave": "give", "began": "begin", "chose": "choose", "drove": "drive",
      "rode": "ride", "ran": "run", "became": "become", "drank": "drink",
      "threw": "throw", "grew": "grow", "flew": "fly", "did": "do",
    };
    const participles = {
      "went": "gone", "ate": "eaten", "came": "come", "wrote": "written",
      "took": "taken", "knew": "known", "gave": "given", "began": "begun",
      "chose": "chosen", "drove": "driven", "rode": "ridden", "ran": "run",
      "became": "become", "did": "done", "drank": "drunk", "threw": "thrown",
      "grew": "grown", "flew": "flown",
    };
    function correctVerb(m, end, choices, reason) {
      const fixed=choices[m[1]];
      if (typeof fixed==="string") suggest(end-m[1].length,end,fixed,reason,"Grammar");
    }
    // No "saw" here. "Did you saw the board?" is already grammatical.
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])(?:(?:i|we|they|you)['’]ve|(?:i|we|they|you|he|she|it)[ \t]+(?:(?:should|would|could|might|must|may)[ \t]+)?(?:have|has|had)(?:n['’]t)?)(?:[ \t]+(?:not|never|already|just|recently))?[ \t]+([a-z]+)(?![\p{L}\p{M}\p{N}_'’-])/giu,
      (m,i,end)=>{
        // "The car I had ran well" is a relative clause.
        if (/[\p{L}\p{N}_][ \t]+$/u.test(source.slice(Math.max(0,i-64),i))) return;
        correctVerb(m,end,participles,"Use the past participle after have, has or had.");
      });
    // Use the same restricted list as desktop Write. Inferring forms from
    // suffixes alone could turn plural nouns like "works" into verbs.
    const baseForms={...past,goes:"go",has:"have",does:"do",knows:"know",likes:"like",
      wants:"want",speaks:"speak",says:"say",thinks:"think",understands:"understand"};
    const subject="(?:i|you|he|she|it|we|they)";
    const auxiliary="(?:(?:do|does|did|could|should|would|must|might)(?:n['’]t)?|"+
      "can|cannot|can['’]t|will|won['’]t|may|shall|shan['’]t)";
    const baseVerb=new RegExp("(?<![\\p{L}\\p{M}\\p{N}_'’-])(?:"+subject+"[ \\t]+"+auxiliary+
      "|(?:(?:what|where|when|why|how)[ \\t]+)?"+auxiliary+"[ \\t]+"+subject+")"+
      "(?:[ \\t]+(?:not|never|already|just|ever))?[ \\t]+([a-z]+)(?![\\p{L}\\p{M}\\p{N}_'’-])","giu");
    scan(baseVerb,(m,i,end)=>{
      // "The work they did went well" is already correct.
      if(sentenceStart(i))correctVerb(m,end,baseForms,"Use the base verb after do, does, did or a modal verb.");
    });
    // Match the desktop's definite count nouns and standalone demonstratives.
    const beForms=new Set(["am","is","are","was","isn't","aren't","wasn't"]);
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])(the[ \t]+(?:answer|document|file|item|message|option|report|request|result|task)(s)?|this|that|these|those)[ \t]+((?:do|does|have|has|is|are|was)(?:n['’]t)?|am)(?=$|[ \t.,!?;:\r\n\v\f\x1c-\x1e\x85\u2028\u2029])/giu,
      (m,i,end)=>{
        const [,subject,pluralSuffix,verb]=m;
        if (!/^[A-Za-z][a-z \t]+$/.test(subject)) return;
        const start=openings.get(i)?.start ?? i;
        const boundary=beforeLayoutSpace(start);
        // Away from the draft opening, even capitalized "That" can be relative.
        if (boundary && (/^that$/i.test(subject) || !/^[A-Z]/.test(subject) ||
            start===boundary || !clearSentenceEnd(boundary))) return;
        const key=verb.replace("’","'");
        if (!/^the[ \t]/i.test(subject) && !beForms.has(key)) return; // "These does" can refer to deer.
        const forms=(pluralSuffix || /^(?:these|those)$/i.test(subject)) ? plural : singular;
        const fixed=forms[key];
        if (fixed) suggest(end-verb.length,end,verb.includes("’")?fixed.replace("'","’"):fixed,
          "Use a verb form that agrees with the subject.","Grammar");
      });
    // Narrow to greetings. A directional "look forward to see the road" is valid.
    const forwardForms={hear:"hearing",meet:"meeting",see:"seeing"};
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])(?:(?:i|we|you|they)[ \t]+look|(?:he|she|it)[ \t]+looks|(?:(?:i(?:[ \t]+am|['’]m)|(?:we|you|they)(?:[ \t]+are|['’]re)|(?:he|she|it)(?:[ \t]+is|['’]s))[ \t]+)?looking)[ \t]+forward[ \t]+to[ \t]+(hear(?=[ \t]+from[ \t]+(?:you|them)(?![\p{L}\p{M}\p{N}_'’-]))|(?:meet|see)(?=[ \t]+(?:you|them)(?![\p{L}\p{M}\p{N}_'’-])))/giu,
      (m,i,end)=>{
        if(sentenceStart(i))correctVerb(m,end,forwardForms,"Use the -ing form after look forward to. Here, to is a preposition.");
      });
    const vowelSound=new Set(("hour honest honour honor apple error example idea issue answer appointment "+
      "invitation opportunity important unexpected urgent interesting old early easy excellent exception email umbrella update account").split(" "));
    const consonantSound=new Set("university useful unique usual user unit union uniform unicorn one".split(" "));
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])([Aa]n?)(?=[ \t]+([a-z]+)(?![\p{L}\p{M}\p{N}_'’-]))/gu,(m,i,end)=>{
      if (/^A/.test(m[1]) && !sentenceStart(i)) return;
      const article=m[1].toLowerCase();
      if (article==="a" ? !vowelSound.has(m[2]) : !consonantSound.has(m[2])) return;
      suggest(i,end,fit(article==="a"?"an":"a",i,end),"Use an before a vowel sound and a before a consonant sound.","Grammar");
    });
    const agreement={he:singular,she:singular,it:singular,we:plural,they:plural,you:plural,
      i:{is:"am",are:"am",has:"have",does:"do","doesn't":"don't",
        "isn't":"am not","aren't":"am not","hasn't":"haven't"},did:past,"didn't":past};
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])(he|she|it|we|they|you|i|did(?:n['’]t)?|could|should|would|might|must)(?=([ \t]+)([a-z]+(?:['’]t)?)(?![\p{L}\p{M}\p{N}_'’-]))/giu,(m,i,end)=>{
      end+=m[2].length+m[3].length;
      const subject=m[1].toLowerCase().replace("’","'"), verb=m[3].replace("’","'");
      const modal=/^(?:could|should|would|might|must)$/.test(subject);
      if(modal){
        if(verb!=="of" || !/^[ \t]+(?:called|gone|been|done|said|seen|known|taken|left|made|started|arrived|asked|sent|written|told|helped|tried|waited|bought|come)\b/i.test(source.slice(end,end+80)))return;
      }else if(subject!=="didn't" && !sentenceStart(i))return;
      const fixed=modal?"have":agreement[subject]?.[verb];
      if(typeof fixed!=="string")return;
      suggest(end-m[3].length,end,m[3].includes("’")?fixed.replace("'","’"):fixed,
        modal?"Use the auxiliary verb have.":"Check the verb form after the preceding word.","Grammar");
    });
    const tone = styles.get(action);
    const styleReason=new Map([["formal","Use more formal wording."],["casual","Use conversational wording."],
      ["polish","Use clearer wording."],["shorten","Use fewer words."]]);
    if (tone) scan(tone.pattern,(m,i,end)=>{
      const key=m[0].toLowerCase().replace(/[ \t]+/g," ").replaceAll("’","'");
      const replacement=tone.map.get(key);
      if(!replacement)return;
      const short=action==="formal"?key:replacement;
      const prefix=source.slice(Math.max(0,i-64),i), following=source.slice(end,end+96);
      if(short.endsWith("n't")){
        const subject=/(?<![\p{L}\p{M}\p{N}_'’-])(I|we|they|you|he|she|it|this|that)[ \t]+$/iu.exec(prefix);
        if(!subject)return;
        const one=/^(?:he|she|it|this|that)$/i.test(subject[1]), first=/^i$/i.test(subject[1]);
        if(!one && ["doesn't","isn't","hasn't"].includes(short))return;
        if(one && ["don't","haven't"].includes(short))return;
        if((one || first) && ["aren't","weren't"].includes(short))return;
        if(!one && !first && short==="wasn't")return;
      }
      if(action==="casual" && replacement.includes("'")){
        if(!/^[ \t]+(?!(?:and|or|but|than|now|then|too|either|if|unless|when|as|though)\b)[a-z]/.test(following))return;
        if(key.endsWith(" have") && /\b(?:do|does|did|will|shall|would|should|can|could|may|might|must|ca|wo|sha)(?:n['’]t)?[ \t]+$/i.test(prefix))return;
        if(key.endsWith(" have") && !/^[ \t]+(?:(?:already|just|never|recently)[ \t]+)?(?:been|done|sent|received|written|seen|completed|finished|reviewed|started|confirmed|asked|decided|arrived|noticed|shared|attached|updated|made)(?![\p{L}\p{M}\p{N}_'’-])/u.test(following))return;
      }
      if(["let me know","thank you"].includes(key) && !sentenceStart(i))return;
      if(key==="assist" && /\b(?:a|an|the|this|that|his|my|your|her|their|our)[ \t]+$/i.test(prefix))return;
      if(key==="do not hesitate to" && !sentenceStart(i)){
        const polite=/\bplease[ \t]+$/i.exec(prefix);
        if(!polite || !sentenceStart(i-polite[0].length))return;
      }
      if(["if you need help","if you require assistance"].includes(key) &&
          !/^(?:$|[.,!?;:\r\n]|[ \t]+(?:with|to|or|and|on|from|please)\b)/i.test(following))return;
      suggest(i,end,fit(replacement,i,end),styleReason.get(action),"Style");
    });
    const otherRegions=new Map([["gb","British"],["ca","Canadian"],["au","Australian"],["nz","New Zealand"],["in","Indian"]]);
    const regional = region==="us" ? regions.us : otherRegions.has(region) ? regions.gb : null;
    scan(/(?<![\p{L}\p{M}\p{N}_'’-])[a-z]+(?:['’][a-z]+)*(?![\p{L}\p{M}\p{N}_'’-])/giu,(m,i,end)=>{
      const word=m[0], key=word.toLowerCase();
      if (/[a-z][A-Z]/.test(word)) return;
      const variant=regional && word===key && noun(source,i,end,word,region);
      if (variant && variant[0]!==word) {
        suggest(i,end,fit(variant[0],i,end),"For "+variant[1]+", consider this spelling in "+(region==="us"?"US":otherRegions.get(region))+" English.","Regional");
      } else if (spelling.has(key) && (word===key ||
          (key!=="grammer" && /^[A-Z][a-z]+$/.test(word) && sentenceStart(i)))) {
        suggest(i,end,fit(spelling.get(key),i,end),"Check this spelling.","Spelling");
      } else if (word===key && regional?.has(key)) {
        suggest(i,end,fit(regional.get(key),i,end),"Optional spelling for consistency with "+(region==="us"?"US":otherRegions.get(region))+" English.","Regional");
      } else {
        let capitalize=/^i(?:['’]|$)/.test(word) || sentenceStart(i);
        if (key==="that") {
          const start=openings.get(i)?.start ?? i;
          const boundary=beforeLayoutSpace(start);
          // Desktop splits on every layout break before checking the preceding context.
          const initial=capitalize || boundary<beforeSpaces(start);
          const prefix=source.slice(Math.max(0,boundary-12),boundary);
          const period=/\p{L}\.$/u.test(prefix) && !abbreviationEnd.test(prefix);
          const emphatic=/(?:\?|[!?]!)$/.test(prefix);
          capitalize=(word==="that" && numericExclamations.has(boundary)) ||
            (initial && (!boundary || period || emphatic || clearSentenceEnd(boundary)));
        }
        if (capitalize) suggest(i,end,capital(word),"Use a capital letter.","Capitalization");
      }
    });
    scan(/(?<![ \t])[ \t]+(?=[,.;:!?])/g,(_,i,end)=>suggest(i,end,"","Remove space before punctuation.","Punctuation"));
    scan(/[,;:!?](?=[a-zA-Z])|(?<=[a-z]{2})\.(?=[A-Z])/g,(m,i,end)=>suggest(i,end,m[0]+" ","Add a space after punctuation.","Punctuation"));
    scan(/(?<=\S) {2,}(?=[\p{L}\p{N}])/gu,(_,i,end)=>suggest(i,end," ","Use a single space.","Spacing"));
    return edits.sort((a,b)=>a.start-b.start);
  }

  window.LanesReview = Object.freeze({review});
})();
