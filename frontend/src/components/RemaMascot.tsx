"use client";

import React from "react";

interface RemaMascotProps {
  variant?: "full" | "head";
  className?: string;
  animated?: boolean;
}

/**
 * Custom vector mascot "Rema" (ResearchMate companion)
 * Styled strictly in the brand palette: #f65c02 (orange), #2d5af7 (cobalt blue), #fffbf4 (cream), #ffffff (white).
 * Includes subtle, organic idle animations (gentle head tilt, natural blinking, soft paw tap).
 */
export default function RemaMascot({
  variant = "full",
  className = "h-12 w-12",
  animated = true,
}: RemaMascotProps) {
  const headCls = animated ? "rema-head-group" : undefined;
  const eyesCls = animated ? "rema-eyes-group" : undefined;
  const pawLCls = animated ? "rema-paw-left" : undefined;
  const pawRCls = animated ? "rema-paw-right" : undefined;
  const shadowCls = animated ? "rema-shadow" : undefined;

  if (variant === "head") {
    return (
      <svg viewBox="0 0 120 112" fill="none" className={className} aria-label="Maskot Rema">
        <g className={headCls}>
          {/* Left & Right Ear Nubs */}
          <rect x="8" y="48" width="14" height="24" rx="6" transform="rotate(-8 8 48)" fill="#162044" />
          <rect x="98" y="50" width="14" height="24" rx="6" transform="rotate(8 98 50)" fill="#162044" />

          {/* Orange Head Silhouette with Signature Top-Right Swoop */}
          <path
            d="M24 58C24 31 38 18 60 18C68 18 76 16 86 10C90 7.5 94 11 91.5 16.5C89.5 21 89.5 25 91.5 29C96.5 37 99 47 99 58C99 84 84 98 60 98C36 98 24 84 24 58Z"
            fill="#f65c02"
          />

          {/* Deep Navy Visor Screen */}
          <rect x="31" y="31" width="58" height="53" rx="22" fill="#162044" />

          {/* Subtle Gloss Highlight on Visor */}
          <path d="M42 40C47 36.5 54 35.5 60 35.5" stroke="#2d5af7" strokeWidth="3" strokeLinecap="round" strokeOpacity="0.45" />

          {/* Happy White Crescent Eyes (Natural Blink) */}
          <g className={eyesCls}>
            <path d="M40 61C40 53.5 45.5 49 51 49C56.5 49 60 53.5 60 61Z" fill="#ffffff" />
            <path d="M64 62C64 54.5 68.5 50 74 50C79.5 50 84 54.5 84 62Z" fill="#ffffff" />
          </g>

          {/* Cute White Smile */}
          <path d="M56 69C56 73.2 59.5 75.5 62.5 75.5C65.5 75.5 68.5 73.2 68.5 69Z" fill="#ffffff" />
        </g>
      </svg>
    );
  }

  return (
    <svg viewBox="0 0 220 205" fill="none" className={className} aria-label="Maskot Rema dengan laptop">
      {/* Ground Soft Shadow */}
      <ellipse cx="110" cy="186" rx="68" ry="8" fill="#162044" fillOpacity="0.2" className={shadowCls} />

      {/* Animated Head Group (Gentle tilt + float + natural eye blink) */}
      <g className={headCls}>
        {/* Left & Right Ear Nubs */}
        <rect x="34" y="79" width="16" height="28" rx="7" transform="rotate(-10 34 79)" fill="#162044" />
        <rect x="170" y="83" width="16" height="28" rx="7" transform="rotate(10 170 83)" fill="#162044" />

        {/* Orange Head Silhouette with Signature Cute Swoop */}
        <path
          d="M46 96C46 53 66 34 106 34C121 34 134 30 150 20C156 16.5 162 21.5 158.5 30C155.5 37 156 44 159.5 51C168.5 63 173 79 173 96C173 136 149 156 109.5 156C70 156 46 136 46 96Z"
          fill="#f65c02"
        />

        {/* Deep Navy Visor Screen */}
        <rect x="59" y="51" width="101" height="90" rx="34" fill="#162044" />

        {/* Subtle Blue Screen Accent */}
        <path d="M77 66C85 60.5 96 59 107 59" stroke="#2d5af7" strokeWidth="4" strokeLinecap="round" strokeOpacity="0.55" />

        {/* Happy White Crescent Eyes (Natural Blink) */}
        <g className={eyesCls}>
          <path d="M73 102C73 90.5 81 83 90 83C99 83 105 90.5 105 102Z" fill="#ffffff" />
          <path d="M115 104C115 92.5 122 85 131 85C140 85 147 92.5 147 104Z" fill="#ffffff" />
        </g>

        {/* Cute White Smile */}
        <path d="M102 114C102 120.5 106.5 124 111 124C115.5 124 120 120.5 120 114Z" fill="#ffffff" />
      </g>

      {/* Little Orange Side Paws (Soft occasional typing tap) */}
      <ellipse cx="64" cy="158" rx="12" ry="11" fill="#f65c02" className={pawLCls} />
      <ellipse cx="156" cy="158" rx="12" ry="11" fill="#f65c02" className={pawRCls} />

      {/* Sleek Cream-White Research Laptop */}
      <rect x="66" y="126" width="88" height="54" rx="12" fill="#fffbf4" stroke="#e4dccb" strokeWidth="2.5" />

      {/* ResearchMate Cobalt Lens Emblem on Laptop Back */}
      <circle cx="110" cy="151" r="10.5" stroke="#2d5af7" strokeWidth="3.5" fill="#ffffff" />
      <circle cx="110" cy="151" r="3.5" fill="#f65c02" />
      <path d="M118 159L123.5 164.5" stroke="#2d5af7" strokeWidth="3.5" strokeLinecap="round" />

      {/* Cute Orange Sitting Feet */}
      <rect x="75" y="164" width="70" height="20" rx="10" fill="#f65c02" />
      <ellipse cx="89" cy="167" rx="12" ry="11" fill="#f65c02" />
      <ellipse cx="131" cy="167" rx="12" ry="11" fill="#f65c02" />
    </svg>
  );
}
