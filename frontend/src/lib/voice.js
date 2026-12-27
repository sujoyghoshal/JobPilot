// Spoken announcements with the browser's built-in speech engine (no data leaves the computer).
const KEY = 'jp_voice'
// Female English voices, best first (macOS, Chrome, Windows, Edge).
const PREFERRED = ['Veena', 'Samantha', 'Google UK English Female', 'Microsoft Neerja', 'Microsoft Heera',
  'Microsoft Zira', 'Karen', 'Moira', 'Tessa', 'Serena', 'Fiona', 'Victoria', 'Google US English']
const FEMALE = /female|veena|samantha|karen|moira|tessa|serena|fiona|victoria|zira|neerja|heera|susan|allison|ava|kate/i

let queue = Promise.resolve()

export function voiceEnabled() { return localStorage.getItem(KEY) !== 'off' }
export function setVoiceEnabled(on) { localStorage.setItem(KEY, on ? 'on' : 'off'); if (!on) window.speechSynthesis?.cancel() }

function pickVoice() {
  const voices = window.speechSynthesis?.getVoices() || []
  const english = voices.filter((v) => /^en[-_]/i.test(v.lang))
  for (const name of PREFERRED) {
    const v = english.find((x) => x.name.includes(name))
    if (v) return v
  }
  return english.find((v) => FEMALE.test(v.name)) || english.find((v) => /en[-_]IN/i.test(v.lang)) || english[0] || null
}

function chime() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)()
    ;[880, 1320].forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain()
      o.type = 'sine'; o.frequency.value = f
      const t = ctx.currentTime + i * 0.12
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.18, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.35)
      o.connect(g).connect(ctx.destination); o.start(t); o.stop(t + 0.4)
    })
    setTimeout(() => ctx.close(), 800)
  } catch { /* no audio */ }
}

export function speak(text, { force = false } = {}) {
  if (!text || !window.speechSynthesis || (!force && !voiceEnabled())) return
  queue = queue.then(() => new Promise((resolve) => {
    chime()
    setTimeout(() => {
      const u = new SpeechSynthesisUtterance(text)
      const v = pickVoice()
      if (v) { u.voice = v; u.lang = v.lang }
      u.rate = 1.0; u.pitch = 1.1; u.volume = 1
      window.dispatchEvent(new Event('jp:speak-start'))
      u.onend = u.onerror = () => { window.dispatchEvent(new Event('jp:speak-end')); resolve() }
      window.speechSynthesis.speak(u)
      setTimeout(resolve, 15000) // never block the queue
    }, 450)
  }))
}

// Voices load asynchronously in Chrome.
if (typeof window !== 'undefined' && window.speechSynthesis) window.speechSynthesis.onvoiceschanged = () => {}

const num = (msg, re) => { const m = msg.match(re); return m ? Number(m[1]) : 0 }

/** Turn one automation log line into a friendly sentence (or null to stay quiet). */
export function sentenceFor(log, name, extra = {}) {
  const hi = name ? `Hi ${name}, ` : ''
  const m = log.message || ''
  if (log.level === 'ERROR') return `${name ? name + ', ' : ''}sorry, there was a problem in the ${log.step} step. Please check the automation log.`
  switch (log.step) {
    case 'run':
      if (m.startsWith('Run started')) return `${hi}I am starting your job search now.`
      if (m.startsWith('Run finished')) return `All done${name ? ', ' + name : ''}. Your job automation finished successfully.`
      return null
    case 'discovery': {
      if (m.includes('new jobs stored')) {
        const n = num(m, /(\d+) new jobs stored/)
        return n ? `I found ${n} new LinkedIn jobs in India.` : 'No new LinkedIn jobs since the last check.'
      }
      if (log.level === 'WARNING') return 'Gmail needs attention. LinkedIn alerts could not be read.'
      return null
    }
    case 'shortlist': {
      const n = num(m, /(\d+) jobs shortlisted/)
      if (!n) return 'No jobs matched your profile this time.'
      const top = (extra.companies || []).slice(0, 4)
      return `${hi}${n} technical jobs match your profile.` + (top.length ? ` Your top matches are ${top.slice(0, -1).join(', ')}${top.length > 1 ? ' and ' : ''}${top[top.length - 1]}.` : '')
    }
    case 'contacts': {
      const n = num(m, /Contacts found for (\d+)/)
      return n ? `I found HR email addresses for ${n} companies.` : null
    }
    case 'resumes': {
      const n = num(m, /(\d+) tailored resumes/)
      return n ? `I created ${n} tailored resumes for you.` : null
    }
    case 'emails': {
      const sentTo = m.match(/^Auto-sent to \S+ for (.+?) \(/)
      if (sentTo) return `${hi}email sent to ${sentTo[1]}.`
      const drafts = num(m, /(\d+) Gmail drafts created/), sent = num(m, /(\d+) emails sent/)
      if (sent) return `${hi}${sent} application emails were sent today.`
      if (drafts) return `${drafts} email drafts are ready for your review.`
      if (m.startsWith('SAFETY STOP')) return 'Email sending is paused for safety. Please check Gmail.'
      return null
    }
    case 'replies': {
      const n = num(m, /(\d+) new replies/)
      return n ? `${hi}you have ${n} new recruiter replies.` : null
    }
    case 'summary':
      return m.startsWith('Summary email sent') ? `${hi}I have emailed you a colourful summary of this run.` : null
    case 'posts':
      return m.startsWith('Imported') ? `${hi}the hiring post was imported.` : null
    default:
      return null
  }
}
