import React from "react";
import {
  AbsoluteFill,
  Easing,
  Sequence,
  interpolate,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export type LiftBar = {
  readonly engine: string;
  readonly bare: number;
  readonly boosted: number;
  readonly delta: string;
  readonly accent: string;
};

export type CompareCard = {
  readonly label: string;
  readonly value: string;
  readonly detail: string;
  readonly tone: "primary" | "local";
};

export type UtterBenchVideoProps = {
  readonly theme: "glass" | "monograph";
  readonly kicker: string;
  readonly headline: string;
  readonly subline: string;
  readonly scene2Title: string;
  readonly scene2Subtitle: string;
  readonly liftBars: readonly LiftBar[];
  readonly scene3Title: string;
  readonly compareCards: readonly CompareCard[];
  readonly ctaUrl: string;
};

const WaveformBars: React.FC<{
  readonly count: number;
  readonly color: string;
  readonly height: number;
}> = ({ count, color, height }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;

  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, height }}>
      {Array.from({ length: count }).map((_, i) => {
        const wave = Math.abs(Math.sin(t * 4.2 + i * 0.48)) * 0.72 + 0.18;
        const env = Math.sin((i / (count - 1)) * Math.PI);
        const barH = Math.max(14, Math.round(height * wave * (0.35 + env * 0.65)));
        return (
          <div
            key={i}
            style={{
              width: 10,
              height: barH,
              borderRadius: 999,
              backgroundColor: color,
              opacity: 0.4 + env * 0.6,
            }}
          />
        );
      })}
    </div>
  );
};

const HookScene: React.FC<{
  readonly isGlass: boolean;
  readonly isVertical: boolean;
  readonly kicker: string;
  readonly headline: string;
  readonly subline: string;
}> = ({ isGlass, isVertical, kicker, headline, subline }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const textColor = isGlass ? "#ffffff" : "#111317";
  const mutedColor = isGlass ? "#dae2fd" : "#434955";
  const accentColor = isGlass ? "#ffffff" : "#0b57d0";
  const padX = isVertical ? 84 : 120;
  const padY = isVertical ? 140 : 100;

  return (
    <AbsoluteFill
      style={{
        padding: `${padY}px ${padX}px`,
        justifyContent: "center",
        gap: isVertical ? 44 : 34,
      }}
    >
      <div
        style={{
          fontSize: isVertical ? 34 : 28,
          fontWeight: 600,
          letterSpacing: "0.06em",
          color: accentColor,
          opacity: interpolate(frame, [0, 0.45 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        {kicker}
      </div>

      <h1
        style={{
          margin: 0,
          fontSize: isVertical ? 96 : 96,
          fontWeight: 700,
          lineHeight: 1.08,
          letterSpacing: "-0.03em",
          color: textColor,
          opacity: interpolate(frame, [0.15 * fps, 0.7 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.bezier(0.16, 1, 0.3, 1),
          }),
          translate: interpolate(frame, [0.15 * fps, 0.7 * fps], ["0px 42px", "0px 0px"], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.bezier(0.16, 1, 0.3, 1),
          }),
        }}
      >
        {headline}
      </h1>

      <p
        style={{
          margin: 0,
          fontSize: isVertical ? 42 : 38,
          fontWeight: 500,
          lineHeight: 1.42,
          color: mutedColor,
          maxWidth: isVertical ? 900 : 1380,
          opacity: interpolate(frame, [0.45 * fps, 1.0 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        {subline}
      </p>

      <div
        style={{
          marginTop: 12,
          opacity: interpolate(frame, [0.6 * fps, 1.15 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        <WaveformBars
          count={isVertical ? 28 : 42}
          color={isGlass ? "#ffffff" : "#111317"}
          height={isVertical ? 116 : 96}
        />
      </div>
    </AbsoluteFill>
  );
};

const AnimatedLiftRow: React.FC<{
  readonly item: LiftBar;
  readonly index: number;
  readonly isGlass: boolean;
  readonly isVertical: boolean;
}> = ({ item, index, isGlass, isVertical }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const delay = Math.round((0.2 + index * 0.22) * fps);
  const end = delay + Math.round(0.85 * fps);

  const progress = interpolate(frame, [delay, end], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.bezier(0.22, 1, 0.36, 1),
  });

  const currentPct = item.bare + (item.boosted - item.bare) * progress;
  const barColor = isGlass ? item.accent : index >= 2 ? "#0b6e4f" : "#0b57d0";
  const trackBg = isGlass ? "rgba(255,255,255,0.12)" : "#e5e3dc";
  const textColor = isGlass ? "#ffffff" : "#111317";

  return (
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 14,
        opacity: interpolate(frame, [delay - 6, delay + 10], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        }),
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 16 }}>
        <span style={{ fontSize: isVertical ? 36 : 34, fontWeight: 600, color: textColor }}>
          {item.engine}
        </span>
        <span
          style={{
            fontSize: isVertical ? 36 : 34,
            fontWeight: 700,
            fontVariantNumeric: "tabular-nums",
            color: barColor,
            whiteSpace: "nowrap",
          }}
        >
          {item.bare}% → {Math.round(currentPct)}% ({item.delta})
        </span>
      </div>
      <div
        style={{
          width: "100%",
          height: isVertical ? 34 : 28,
          borderRadius: isGlass ? 999 : 6,
          backgroundColor: trackBg,
          overflow: "hidden",
          position: "relative",
        }}
      >
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            bottom: 0,
            width: `${item.bare}%`,
            backgroundColor: isGlass ? "rgba(255,255,255,0.28)" : "#aba698",
          }}
        />
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            bottom: 0,
            width: `${currentPct}%`,
            backgroundColor: barColor,
            borderRadius: isGlass ? 999 : 6,
          }}
        />
      </div>
    </div>
  );
};

const Deck30Scene: React.FC<{
  readonly isGlass: boolean;
  readonly isVertical: boolean;
  readonly title: string;
  readonly subtitle: string;
  readonly liftBars: readonly LiftBar[];
}> = ({ isGlass, isVertical, title, subtitle, liftBars }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const textColor = isGlass ? "#ffffff" : "#111317";
  const subColor = isGlass ? "#dae2fd" : "#434955";
  const cardBg = isGlass ? "rgba(255,255,255,0.12)" : "#ffffff";
  const cardBorder = isGlass ? "rgba(255,255,255,0.26)" : "#d5d2c8";

  return (
    <AbsoluteFill
      style={{
        padding: isVertical ? "120px 84px" : "84px 120px",
        justifyContent: "center",
        gap: isVertical ? 42 : 30,
      }}
    >
      <div
        style={{
          opacity: interpolate(frame, [0, 0.45 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        <h2
          style={{
            margin: "0 0 14px",
            fontSize: isVertical ? 76 : 68,
            fontWeight: 700,
            lineHeight: 1.1,
            letterSpacing: "-0.03em",
            color: textColor,
          }}
        >
          {title}
        </h2>
        <div style={{ fontSize: isVertical ? 38 : 34, fontWeight: 500, color: subColor, lineHeight: 1.35 }}>
          {subtitle}
        </div>
      </div>

      <div
        style={{
          padding: isVertical ? "44px 38px" : "36px 44px",
          borderRadius: isGlass ? 28 : 12,
          backgroundColor: cardBg,
          border: `2px solid ${cardBorder}`,
          display: "flex",
          flexDirection: "column",
          gap: isVertical ? 34 : 26,
        }}
      >
        {liftBars.map((item, index) => (
          <AnimatedLiftRow
            key={item.engine}
            item={item}
            index={index}
            isGlass={isGlass}
            isVertical={isVertical}
          />
        ))}
      </div>
    </AbsoluteFill>
  );
};

const FinaleScene: React.FC<{
  readonly isGlass: boolean;
  readonly isVertical: boolean;
  readonly title: string;
  readonly compareCards: readonly CompareCard[];
  readonly ctaUrl: string;
}> = ({ isGlass, isVertical, title, compareCards, ctaUrl }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const textColor = isGlass ? "#ffffff" : "#111317";
  const subColor = isGlass ? "#dae2fd" : "#434955";
  const cardBg = isGlass ? "rgba(255,255,255,0.16)" : "#ffffff";
  const cardBorder = isGlass ? "rgba(255,255,255,0.3)" : "#d5d2c8";

  return (
    <AbsoluteFill
      style={{
        padding: isVertical ? "128px 84px" : "92px 120px",
        justifyContent: "center",
        gap: isVertical ? 44 : 34,
      }}
    >
      <h2
        style={{
          margin: 0,
          fontSize: isVertical ? 80 : 72,
          fontWeight: 700,
          lineHeight: 1.1,
          letterSpacing: "-0.03em",
          color: textColor,
          opacity: interpolate(frame, [0, 0.5 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        {title}
      </h2>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: isVertical ? "1fr" : "1fr 1fr",
          gap: 28,
          scale: interpolate(frame, [0.2 * fps, 0.85 * fps], [0.94, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
            easing: Easing.bezier(0.22, 1, 0.36, 1),
          }),
          opacity: interpolate(frame, [0.2 * fps, 0.75 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        {compareCards.map((card) => {
          const valColor =
            card.tone === "local"
              ? isGlass
                ? "#6ee7b7"
                : "#0b6e4f"
              : isGlass
                ? "#ffffff"
                : "#0b57d0";
          return (
            <div
              key={card.label}
              style={{
                padding: 40,
                borderRadius: isGlass ? 28 : 12,
                backgroundColor: cardBg,
                border: `2px solid ${cardBorder}`,
              }}
            >
              <div style={{ fontSize: 34, color: subColor, marginBottom: 12 }}>{card.label}</div>
              <div
                style={{
                  fontSize: 104,
                  fontWeight: 700,
                  letterSpacing: "-0.04em",
                  fontVariantNumeric: "tabular-nums",
                  color: valColor,
                }}
              >
                {card.value}
              </div>
              <div style={{ fontSize: 32, color: subColor, lineHeight: 1.35 }}>{card.detail}</div>
            </div>
          );
        })}
      </div>

      <div
        style={{
          marginTop: 12,
          padding: "24px 36px",
          borderRadius: isGlass ? 999 : 8,
          backgroundColor: isGlass ? "#ffffff" : "#111317",
          color: isGlass ? "#1f2430" : "#ffffff",
          fontSize: isVertical ? 38 : 34,
          fontWeight: 700,
          alignSelf: "flex-start",
          opacity: interpolate(frame, [0.75 * fps, 1.3 * fps], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          }),
        }}
      >
        {ctaUrl}
      </div>
    </AbsoluteFill>
  );
};

export const UtterBenchVideo: React.FC<UtterBenchVideoProps> = ({
  theme,
  kicker,
  headline,
  subline,
  scene2Title,
  scene2Subtitle,
  liftBars,
  scene3Title,
  compareCards,
  ctaUrl,
}) => {
  const { width, height, fps } = useVideoConfig();
  const isVertical = height > width;
  const isGlass = theme === "glass";

  const backgroundStyle: React.CSSProperties = isGlass
    ? {
        background:
          "radial-gradient(ellipse 85% 75% at 15% 12%, #1e3a8a 0%, transparent 62%), radial-gradient(ellipse 75% 70% at 85% 20%, #7e22ce 0%, transparent 60%), radial-gradient(ellipse 75% 65% at 50% 92%, #db2777 0%, transparent 65%), linear-gradient(155deg, #0b1326 0%, #151738 55%, #1d1234 100%)",
      }
    : {
        backgroundColor: "#f4f3ee",
        backgroundImage:
          "linear-gradient(to right, rgba(17,19,23,0.045) 1px, transparent 1px), linear-gradient(to bottom, rgba(17,19,23,0.045) 1px, transparent 1px)",
        backgroundSize: "48px 48px",
      };

  return (
    <AbsoluteFill
      style={{
        ...backgroundStyle,
        fontFamily: isGlass
          ? "'PingFang SC', 'Hiragino Sans GB', 'Noto Sans SC', Inter, -apple-system, BlinkMacSystemFont, sans-serif"
          : "'PingFang SC', 'Hiragino Sans GB', 'Noto Sans SC', 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, sans-serif",
      }}
    >
      <Sequence from={0} durationInFrames={3 * fps} name="Hook">
        <HookScene
          isGlass={isGlass}
          isVertical={isVertical}
          kicker={kicker}
          headline={headline}
          subline={subline}
        />
      </Sequence>
      <Sequence from={3 * fps} durationInFrames={3 * fps} name="Deck-30 Lift">
        <Deck30Scene
          isGlass={isGlass}
          isVertical={isVertical}
          title={scene2Title}
          subtitle={scene2Subtitle}
          liftBars={liftBars}
        />
      </Sequence>
      <Sequence from={6 * fps} durationInFrames={3 * fps} name="Finale">
        <FinaleScene
          isGlass={isGlass}
          isVertical={isVertical}
          title={scene3Title}
          compareCards={compareCards}
          ctaUrl={ctaUrl}
        />
      </Sequence>
    </AbsoluteFill>
  );
};
