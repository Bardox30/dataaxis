import { useEffect, useRef } from 'react'
import {
  createChart, AreaSeries, CandlestickSeries, createSeriesMarkers,
  type IChartApi, type ISeriesApi, type IPriceLine, type Time,
} from 'lightweight-charts'

export interface ChartMarker {
  time: number       // unix seconds
  color: string
  shape: 'arrowUp' | 'arrowDown' | 'circle'
}

export interface ReferenceLine {
  price: number
  color: string
  title?: string
}

export interface Candle {
  time: number   // unix seconds
  open: number; high: number; low: number; close: number
}

interface Props {
  markers:        ChartMarker[]
  height?:        number
  referenceLine?: ReferenceLine   // ej. precio objetivo a superar de una ronda Up/Down
  secondsVisible?: boolean        // true para ventanas cortas (ronda en vivo de 5 min)
  mode?:          'area' | 'candlestick'   // 'candlestick' = igual que el gráfico de Polymarket
  data?:          { time: number; value: number }[]   // modo 'area'
  candleData?:    Candle[]                            // modo 'candlestick'
}

export default function PriceChart({
  markers, height = 220, referenceLine, secondsVisible = false,
  mode = 'area', data = [], candleData = [],
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef      = useRef<IChartApi | null>(null)
  const seriesRef      = useRef<ISeriesApi<'Area'> | ISeriesApi<'Candlestick'> | null>(null)
  const priceLineRef   = useRef<IPriceLine | null>(null)

  useEffect(() => {
    if (!containerRef.current) return

    const chart = createChart(containerRef.current, {
      height,
      layout: { background: { color: 'transparent' }, textColor: '#9ca3af', fontSize: 11 },
      grid: { vertLines: { color: '#374151' }, horzLines: { color: '#374151' } },
      timeScale: { timeVisible: true, secondsVisible, borderColor: '#374151' },
      rightPriceScale: { borderColor: '#374151' },
      crosshair: { mode: 0 },
      handleScale: {
        mouseWheel: true, pinch: true,
        axisPressedMouseMove: true, axisDoubleClickReset: true,
      },
      handleScroll: {
        mouseWheel: true, pressedMouseMove: true,
        horzTouchDrag: true, vertTouchDrag: true,
      },
    })

    const series = mode === 'candlestick'
      ? chart.addSeries(CandlestickSeries, {
          upColor: '#34d399', downColor: '#f87171',
          borderUpColor: '#34d399', borderDownColor: '#f87171',
          wickUpColor: '#34d399', wickDownColor: '#f87171',
        })
      : chart.addSeries(AreaSeries, {
          lineColor: '#34d399', topColor: 'rgba(52, 211, 153, 0.28)', bottomColor: 'rgba(52, 211, 153, 0.02)',
          lineWidth: 2, priceLineVisible: false, lastValueVisible: true,
        })

    chartRef.current  = chart
    seriesRef.current = series

    const handleResize = () => chart.applyOptions({ width: containerRef.current!.clientWidth })
    handleResize()
    window.addEventListener('resize', handleResize)

    return () => {
      window.removeEventListener('resize', handleResize)
      chart.remove()
      chartRef.current  = null
      seriesRef.current = null
    }
  }, [height, secondsVisible, mode])

  useEffect(() => {
    if (!seriesRef.current) return
    if (mode === 'candlestick') {
      (seriesRef.current as ISeriesApi<'Candlestick'>).setData(
        candleData.map((c) => ({ time: c.time as Time, open: c.open, high: c.high, low: c.low, close: c.close }))
      )
    } else {
      (seriesRef.current as ISeriesApi<'Area'>).setData(
        data.map((d) => ({ time: d.time as Time, value: d.value }))
      )
    }
    chartRef.current?.timeScale().fitContent()
  }, [data, candleData, mode])

  useEffect(() => {
    if (!seriesRef.current) return
    if (priceLineRef.current) {
      seriesRef.current.removePriceLine(priceLineRef.current)
      priceLineRef.current = null
    }
    if (referenceLine) {
      priceLineRef.current = seriesRef.current.createPriceLine({
        price: referenceLine.price,
        color: referenceLine.color,
        lineWidth: 1,
        lineStyle: 2, // dashed
        axisLabelVisible: true,
        title: referenceLine.title ?? '',
      })
    }
  }, [referenceLine])

  useEffect(() => {
    if (!seriesRef.current) return
    const plugin = createSeriesMarkers(
      seriesRef.current,
      // sin texto: con muchas rondas (24h) las etiquetas se amontonan y quedan ilegibles —
      // el color + la forma de flecha ya distinguen UP de DOWN sin necesidad de texto
      markers.map((m) => ({ time: m.time as Time, color: m.color, shape: m.shape, position: 'inBar' as const }))
    )
    return () => plugin.detach()
  }, [markers])

  return <div ref={containerRef} className="w-full" />
}
