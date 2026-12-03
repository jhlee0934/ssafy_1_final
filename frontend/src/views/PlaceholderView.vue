<script setup>
import { useRoute } from 'vue-router'

// 화면 카드(S3-2~S3-4 등)가 router/index.js에서 자기 라우트의 컴포넌트를 바꿔 끼운다
const route = useRoute()
</script>

<template>
  <section>
    <h1>{{ route.meta.title }}</h1>
    <p>준비 중입니다.</p>
  </section>
</template>
