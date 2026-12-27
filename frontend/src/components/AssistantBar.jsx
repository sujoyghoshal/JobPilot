import { useEffect, useRef, useState } from 'react'
import { Mic, MicOff, Music, Music2, Trash2 } from 'lucide-react'
import { api } from '../lib/api'
import { setVoiceEnabled, speak } from '../lib/voice'

const DEFAULT_MUSIC = 'https://www.youtube.com/watch?v=u-zWdrHGBfg&list=RDu-zWdrHGBfg&start_radio=1'
const MUSIC_KEY = 'jp_music_url'

function parseYouTube(url) {
  try {
    const u = new URL(url)
    if (!/(^|\.)youtube\.com$|(^|\.)youtu\.be$/.test(u.hostname)) return null
    const v = u.hostname.endsWith('youtu.be') ? u.pathname.slice(1) : u.searchParams.get('v')
    const list = u.searchParams.get('list')
    return v || list ? { v, list } : null
  } catch { return null }
}

let ytReady
function loadYT() {
  if (ytReady) return ytReady
  ytReady = new Promise((resolve) => {
    if (window.YT?.Player) return resolve(window.YT)
    window.onYouTubeIframeAPIReady = () => resolve(window.YT)
    const s = document.createElement('script')
    s.src = 'https://www.youtube.com/iframe_api'
    document.head.appendChild(s)
  })
  return ytReady
}

/** Mic commands, background music (YouTube, official player) and "Delete all & run again". */
export default function AssistantBar({ name, status, onChanged }) {
  // ---------- music ----------
  const [musicOn, setMusicOn] = useState(false)
  const [url, setUrl] = useState(localStorage.getItem(MUSIC_KEY) || DEFAULT_MUSIC)
  const [editing, setEditing] = useState(false)
  const player = useRef(null)
  const holder = useRef(null)
  const VOLUME = 30

  const startMusic = async (link = url) => {
    const yt = parseYouTube(link)
    if (!yt) { speak('That is not a YouTube link.', { force: true }); return }
    const YT = await loadYT()
    player.current?.destroy?.()
    const el = document.createElement('div')
    holder.current.innerHTML = ''
    holder.current.appendChild(el)
    player.current = new YT.Player(el, {
      width: 220, height: 124, videoId: yt.v || undefined,
      playerVars: { autoplay: 1, controls: 1, rel: 0, ...(yt.list ? { listType: 'playlist', list: yt.list } : {}), ...(yt.list && !yt.v ? {} : {}) },
      events: {
        onReady: (e) => { e.target.setVolume(VOLUME); e.target.setPlaybackRate(0.75); e.target.playVideo() },
        onStateChange: (e) => { if (e.data === 1) e.target.setPlaybackRate(0.75) },
      },
    })
    setMusicOn(true)
  }
  const stopMusic = () => { player.current?.destroy?.(); player.current = null; if (holder.current) holder.current.innerHTML = ''; setMusicOn(false) }

  // Lower the music while the assistant talks.
  useEffect(() => {
    const down = () => player.current?.setVolume?.(8)
    const up = () => player.current?.setVolume?.(VOLUME)
    window.addEventListener('jp:speak-start', down)
    window.addEventListener('jp:speak-end', up)
    return () => { window.removeEventListener('jp:speak-start', down); window.removeEventListener('jp:speak-end', up) }
  }, [])

  // ---------- reset ----------
  const [busy, setBusy] = useState(false)
  const reset = async () => {
    const typed = window.prompt('This deletes ALL jobs, matches, resumes, emails and logs (a backup is saved first), then fetches LinkedIn jobs again.\n\nType DELETE to confirm:')
    if (typed !== 'DELETE') return
    setBusy(true)
    try {
      const r = await api.post('/automation/reset-and-run', { confirm: 'DELETE' })
      speak(`Okay ${name || ''}. Everything was cleared and a backup was saved. I am fetching your jobs again now.`)
      onChanged?.(r)
    } catch (e) { speak('Sorry, I could not clear the data. ' + e.message, { force: true }) } finally { setBusy(false) }
  }

  // ---------- mic commands ----------
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition
  const [listening, setListening] = useState(false)
  const [heard, setHeard] = useState('')
  const rec = useRef(null)

  const handle = async (text) => {
    const t = text.toLowerCase()
    setHeard(text)
    const say = (m) => speak(m, { force: true })
    try {
      if (/\b(run|start|search|fetch)\b/.test(t)) { await api.post('/automation/run', { dry_run: false }); say(`Starting your job search now${name ? ', ' + name : ''}.`) }
      else if (/\bpause\b|\bstop automation\b/.test(t)) { await api.post('/automation/pause'); say('Automation paused.') }
      else if (/\bresume\b|\bcontinue\b/.test(t)) { await api.post('/automation/resume'); say('Automation resumed.') }
      else if (/\b(status|report|update|today|how many)\b/.test(t)) {
        const s = status?.last_run?.stats || {}
        say(`Today I found ${s.new_jobs ?? 0} new jobs. ${s.shortlisted ?? 0} technical jobs match your profile, ${s.resumes ?? 0} resumes were made, and ${(s.sent ?? 0)} emails were sent.`)
      } else if (/\b(match|matches|shortlist|companies)\b/.test(t)) {
        const r = await api.get('/jobs?shortlisted=true&limit=8')
        const top = [...new Set((r.items || []).map((j) => j.company))].slice(0, 5)
        say(top.length ? `Your top matching companies are ${top.join(', ')}.` : 'No matching jobs yet.')
      } else if (/\b(stop|pause) music\b|\bmusic off\b/.test(t)) { stopMusic(); say('Music stopped.') }
      else if (/\b(play|start) music\b|\bmusic on\b|\bsong\b/.test(t)) { await startMusic(); say('Playing your music.') }
      else if (/\bvoice off\b|\bmute\b|\bquiet\b/.test(t)) { say('Okay, voice off.'); setVoiceEnabled(false) }
      else if (/\bvoice on\b|\bunmute\b/.test(t)) { setVoiceEnabled(true); say('Voice on.') }
      else say('Sorry, I did not get that. Say run, pause, resume, status, matches, play music or stop music.')
    } catch (e) { say('Sorry, that did not work. ' + e.message) }
  }

  const toggleMic = () => {
    if (!Rec) { speak('Voice commands need Google Chrome or Microsoft Edge.', { force: true }); return }
    if (listening) { rec.current?.stop(); setListening(false); return }
    const r = new Rec()
    r.lang = 'en-IN'; r.continuous = true; r.interimResults = false
    r.onresult = (e) => { const res = e.results[e.results.length - 1]; if (res.isFinal) handle(res[0].transcript) }
    r.onend = () => { if (rec.current === r && listeningRef.current) r.start() } // keep listening until turned off
    r.onerror = (e) => { if (e.error === 'not-allowed') { setListening(false); listeningRef.current = false } }
    rec.current = r
    listeningRef.current = true
    r.start()
    setListening(true)
    speak(`I am listening${name ? ', ' + name : ''}. Say run, status, matches, or play music.`, { force: true })
  }
  const listeningRef = useRef(false)
  useEffect(() => { listeningRef.current = listening }, [listening])
  useEffect(() => () => { listeningRef.current = false; rec.current?.stop(); player.current?.destroy?.() }, [])

  const chip = 'inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium transition'
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-sky-900/50 px-5 py-2">
      <button onClick={toggleMic} className={`${chip} ${listening ? 'bg-rose-500/20 text-rose-200' : 'bg-white/5 text-slate-300 hover:bg-white/10'}`}
        title="Voice commands: run, pause, resume, status, matches, play music, stop music">
        {listening ? <><span className="h-2 w-2 animate-pulse rounded-full bg-rose-400" /><Mic className="h-3.5 w-3.5" />Mic on · listening</> : <><MicOff className="h-3.5 w-3.5" />Mic off</>}
      </button>
      {heard && listening && <span className="text-xs italic text-slate-400">“{heard}”</span>}

      <button onClick={() => (musicOn ? stopMusic() : startMusic())} className={`${chip} ${musicOn ? 'bg-pink-500/20 text-pink-200' : 'bg-white/5 text-slate-300 hover:bg-white/10'}`}>
        {musicOn ? <><Music2 className="h-3.5 w-3.5 animate-pulse" />Music on (slow)</> : <><Music className="h-3.5 w-3.5" />Music off</>}
      </button>
      <button onClick={() => setEditing(!editing)} className="text-xs text-sky-300/70 hover:underline">change song</button>
      {editing && (
        <form className="flex gap-1" onSubmit={(e) => { e.preventDefault(); localStorage.setItem(MUSIC_KEY, url); setEditing(false); startMusic(url) }}>
          <input className="w-72 rounded border border-sky-800 bg-[#0b1d3f] px-2 py-0.5 text-xs text-slate-200" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="YouTube video or playlist link" />
          <button className="rounded bg-sky-600 px-2 text-xs text-white">Play</button>
        </form>
      )}

      <button onClick={reset} disabled={busy || status?.running} className={`${chip} ml-auto bg-rose-600/80 text-white hover:bg-rose-600 disabled:opacity-50`}>
        <Trash2 className="h-3.5 w-3.5" />{busy ? 'Clearing…' : 'Delete all & run again'}
      </button>
      <div ref={holder} className={musicOn ? 'w-full overflow-hidden rounded-lg sm:w-auto' : 'hidden'} />
    </div>
  )
}
