<script setup lang="ts">
defineProps<{kind:string;id:string}>()
</script>
<template>
<g stroke-linejoin="round" stroke-width="1.2" stroke="#436e86">
  <template v-if="kind.includes('tank')||kind==='channel'||kind==='outlet'">
    <path d="M-33 0L-4 13 34 -3V9L-4 25 -33 12Z" fill="#d9e7ef"/>
    <path d="M-4 13V25L34 9V-3Z" fill="#90b3c7"/>
    <path d="M-33 0L5 -16 34 -3 -4 13Z" fill="#f3f8fc"/>
    <path d="M-26 0L5 -13 27 -3 -4 10Z" fill="#43c1c3" stroke="#2c989f"/>
    <path v-if="kind==='channel'||id==='mbr_tank'" d="M-19 -4L1 5 M-13 -7L7 2 M-7 -10L13 -1 M-1 -13L19 -4" stroke="#35607b" stroke-width="3"/>
    <g v-else>
      <path d="M-16 -9L15 5V-1L-16 -15Z" fill="#ffcf78"/>
      <path d="M-16 -12L15 2 M-7 -11V-5 M6 -5V1"/>
      <path d="M-22 1L-10 6M8 -9L19 -4" stroke="white"/>
    </g>
  </template>
  <template v-else>
    <path d="M-28 -5L-2 7 28 -6V11L-2 24 -28 12Z" fill="#d4e6ed"/>
    <path d="M-2 7L28 -6V11L-2 24Z" fill="#87abbf"/>
    <path d="M-28 -5L2 -18 28 -6 -2 7Z" fill="#f9fcff"/>
    <path d="M-24 1L-7 9M4 9L23 1" stroke="#205777" stroke-width="5" stroke-dasharray="4 2"/>
    <ellipse v-for="x in [-9,6]" :key="x" :cx="x" cy="-5" rx="6" ry="3.4" fill="#61849b"/>
    <path d="M-15 -5V-11 M-3 -5V-11 M0 -5V-11 M12 -5V-11"/>
    <ellipse v-for="x in [-9,6]" :key="x" :cx="x" cy="-11" rx="6" ry="3.4" fill="#99d9d3"/>
  </template>
</g>
</template>
