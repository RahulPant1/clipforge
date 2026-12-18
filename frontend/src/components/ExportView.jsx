import { api } from '../api.js'
import OutputControls from './OutputControls.jsx'

export default function ExportView({ item, onOpen }) {
  const src = api.scriptShortFile(item.id, 'short.mp4')
  return <section className="card form">
    <h2>{item.title || 'Narrated short'}</h2>
    <video controls playsInline className="srcvid" src={src} preload="metadata" />
    <OutputControls src={src} label="Download video" download="script-short.mp4"
      edit={item.draft ? () => onOpen({ screen: 'draft', id: item.draft }) : undefined} />
    <a href={api.scriptShortFile(item.id, 'captions.srt')} download>Download captions</a>
  </section>
}
