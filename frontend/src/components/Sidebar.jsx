import { Activity, FileClock, Files, LayoutDashboard, Network, Settings2, ShieldCheck, Users, Workflow } from 'lucide-react'

export default function Sidebar() {
  return <aside className="sidebar">
    <div className="brand"><div className="brand-mark"><ShieldCheck size={21} /></div><div><strong>CyberTrace</strong><small>FORENSICS WORKSPACE</small></div></div>
    <div className="workspace-label">WORKSPACE</div>
    <nav>
      <a className="nav-item active"><LayoutDashboard size={17} />Overview</a>
      <a className="nav-item"><Files size={17} />Evidence</a>
      <a className="nav-item"><Activity size={17} />Event timeline</a>
      <a className="nav-item"><Workflow size={17} />Processes</a>
      <a className="nav-item"><Network size={17} />Network activity</a>
      <a className="nav-item"><Users size={17} />Subjects</a>
    </nav>
    <div className="sidebar-bottom"><a className="nav-item"><Settings2 size={17} />Settings</a><div className="analyst"><div className="avatar">DA</div><div><strong>Digital Analyst</strong><small>Investigation team</small></div><span className="online-dot" /></div></div>
  </aside>
}
