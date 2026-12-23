<script setup>
import { useRoute } from 'vue-router'
import { NOT_FOUND_TEXT } from '../copy.js'

// 명세서 5.2의 화면은 모두 제 컴포넌트로 바뀌었고, 지금은 없는 주소(not-found)만 이 자리를 쓴다
const route = useRoute()
</script>

<template>
  <section class="page missing">
    <div>
      <h1>{{ route.meta.title }}</h1>
      <p class="caption">{{ NOT_FOUND_TEXT }}</p>
    </div>
    <RouterLink to="/portfolio" class="button">포트폴리오로 돌아가기</RouterLink>
  </section>
</template>

<style scoped>
.missing { align-items: flex-start; padding-top: 15vh; }
</style>
