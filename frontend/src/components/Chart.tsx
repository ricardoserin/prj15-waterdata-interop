import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, CustomChart, LineChart, ScatterChart } from "echarts/charts";
import { GridComponent, LegendComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import { SVGRenderer } from "echarts/renderers";

echarts.use([BarChart, CustomChart, LineChart, ScatterChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, SVGRenderer]);

export const CHART_THEME = {
  color: ["#1f6a86", "#b4421f", "#2f7d62", "#a86f16", "#6b5ea8", "#4a5a63"],
  textStyle: { fontFamily: "Barlow, 'Segoe UI', Arial, sans-serif", color: "#18262e" },
  axisLabel: { color: "#4a5a63" },
  grid: { left: 56, right: 24, top: 36, bottom: 44 },
};

export interface ChartHandle {
  toSvg: () => { svg: string; width: number; height: number } | null;
}

interface Props {
  option: echarts.EChartsCoreOption;
  height?: number;
  ariaLabel: string;
}

/** Gráfico ECharts con renderizador SVG (nítido y exportable a SVG sin pérdida). */
export const Chart = forwardRef<ChartHandle, Props>(function Chart({ option, height = 340, ariaLabel }, ref) {
  const el = useRef<HTMLDivElement>(null);
  const inst = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "svg" });
    inst.current = chart;
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => chart.resize()) : null;
    ro?.observe(el.current);
    return () => {
      ro?.disconnect();
      chart.dispose();
      inst.current = null;
    };
  }, []);

  useEffect(() => {
    inst.current?.setOption(option, { notMerge: true });
  }, [option]);

  useImperativeHandle(ref, () => ({
    toSvg: () => {
      const c = inst.current;
      if (!c) return null;
      return { svg: c.renderToSVGString(), width: c.getWidth(), height: c.getHeight() };
    },
  }));

  return <div ref={el} className="chart" style={{ height }} role="img" aria-label={ariaLabel} />;
});
