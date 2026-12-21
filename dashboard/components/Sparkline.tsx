"use client";

import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";

interface SparklineProps {
  data: number[];
  id: string;
  label: string;
}

const GREEN = "#22c55e";
const RED = "#ef4444";

/** Smooth purple area with a green dot on the peak and a red dot on the low. */
export function Sparkline({ data, id, label }: SparklineProps) {
  const points = data.map((v, i) => ({ i, v }));
  const max = data.indexOf(Math.max(...data));
  const min = data.indexOf(Math.min(...data));
  const lo = Math.min(...data);
  const hi = Math.max(...data);
  const pad = (hi - lo) * 0.15 || 1;
  return (
    <div className="spark" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 280, height: 80 }}>
        <AreaChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 8 }}>
          <defs>
            <linearGradient id={`g-${id}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#7b3fe4" stopOpacity={0.35} />
              <stop offset="100%" stopColor="#7b3fe4" stopOpacity={0.05} />
            </linearGradient>
          </defs>
          <YAxis hide domain={[lo - pad * 2, hi + pad]} />
          <Area
            type="monotone"
            dataKey="v"
            stroke="#8b5cf6"
            strokeWidth={2}
            fill={`url(#g-${id})`}
            isAnimationActive={false}
            activeDot={false}
            dot={(p: { cx?: number; cy?: number; index?: number }) => {
              const key = `d-${p.index}`;
              if (p.cx === undefined || p.cy === undefined) return <g key={key} />;
              if (p.index === max) return <circle key={key} cx={p.cx} cy={p.cy} r={4} fill={GREEN} />;
              if (p.index === min) return <circle key={key} cx={p.cx} cy={p.cy} r={4} fill={RED} />;
              return <g key={key} />;
            }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
