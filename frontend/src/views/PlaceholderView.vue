<script setup>
import { useRoute } from 'vue-router'

// 명세서 5.2의 화면은 모두 제 컴포넌트로 바뀌었고, 지금은 없는 주소(not-found)만 이 자리를 쓴다
const route = useRoute()
</script>

<template>
  <section>
    <h1>{{ route.meta.title }}</h1>
    <p>준비 중입니다.</p>
  </section>
</template>
