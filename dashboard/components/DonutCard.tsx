"use client";

import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import type { NamedValue } from "@/lib/types";
import { money, pct } from "@/lib/format";

interface DonutProps {
  data: NamedValue[];
  colors: Record<string, string>;
  label: string;
}

interface LabelProps {
  cx: number; cy: number; midAngle: number; outerRadius: number; value: number; percent: number;
}

const RAD = Math.PI / 180;

function renderLabel({ cx, cy, midAngle, outerRadius, value, percent }: LabelProps) {
  const r = outerRadius + 16;
  const x = cx + r * Math.cos(-midAngle * RAD);
  const y = cy + r * Math.sin(-midAngle * RAD);
  const anchor = x > cx ? "start" : "end";
  return (
    <text x={x} y={y} fill="#f1eefb" fontSize={11} textAnchor={anchor} dominantBaseline="central">
      <tspan x={x} dy="-0.55em">{money(value)}</tspan>
      <tspan x={x} dy="1.2em">({pct(percent * 100)})</tspan>
    </text>
  );
}

export function DonutChart({ data, colors, label }: DonutProps) {
  return (
    <div className="donut">
      <div className="donut__plot" role="img" aria-label={label}>
        <ResponsiveContainer width="100%" height="100%" minWidth={0} initialDimension={{ width: 260, height: 190 }}>
          <PieChart margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius="62%"
              outerRadius="82%"
              startAngle={90}
              endAngle={-270}
              paddingAngle={0}
              stroke="none"
              isAnimationActive={false}
              label={(p) => renderLabel(p as unknown as LabelProps)}
              labelLine={{ stroke: "#6b6785", strokeWidth: 1 }}
            >
              {data.map((d) => (
                <Cell key={d.name} fill={colors[d.name]} />
              ))}
            </Pie>
            <Tooltip
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <div className="tip">
                    <strong>{String(payload[0].name)}</strong>
                    <span>{money(Number(payload[0].value))}</span>
                  </div>
                ) : null
              }
            />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="legend">
        {data.map((d) => (
          <li key={d.name}>
            <span className="legend__dot" style={{ background: colors[d.name] }} aria-hidden="true" />
            {d.name}
          </li>
        ))}
      </ul>
    </div>
  );
}
