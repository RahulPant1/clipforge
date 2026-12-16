import DailyDose from '../src/components/DailyDose.jsx'
import { createRoot } from 'react-dom/client'
import PodcastStories from '../src/components/TeenTaal.jsx'
import ScriptShort from '../src/components/ScriptShort.jsx'
import '../src/styles.css'

const screen = new URLSearchParams(window.location.search).get('screen')
createRoot(document.getElementById('root')).render(screen === 'daily' ? <DailyDose /> : screen === 'video' ? <ScriptShort /> : <PodcastStories />)
