import { NavLink, Route, Routes, Navigate } from "react-router-dom";
import Overview from "./screens/Overview.jsx";
import Topology from "./screens/Topology.jsx";
import Forecast from "./screens/Forecast.jsx";
import WhatIf from "./screens/WhatIf.jsx";
import Optimization from "./screens/Optimization.jsx";

const NAV_ITEMS = [
  { path: "/overview", label: "Network overview" },
  { path: "/topology", label: "Topology" },
  { path: "/forecast", label: "Traffic forecast" },
  { path: "/whatif", label: "What-if simulator" },
  { path: "/optimization", label: "Optimization" },
];

export default function App() {
  return (
    <div className="app-shell">
      <nav className="sidebar">
        <div className="sidebar-title">
          <div className="twin-mark">5G DIGITAL TWIN</div>
          <div className="twin-sub">Resource optimization control panel</div>
        </div>
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.path}
            to={item.path}
            className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}
          >
            {item.label}
          </NavLink>
        ))}
      </nav>

      <main className="main">
        <Routes>
          <Route path="/" element={<Navigate to="/overview" replace />} />
          <Route path="/overview" element={<Overview />} />
          <Route path="/topology" element={<Topology />} />
          <Route path="/forecast" element={<Forecast />} />
          <Route path="/whatif" element={<WhatIf />} />
          <Route path="/optimization" element={<Optimization />} />
        </Routes>
      </main>
    </div>
  );
}
