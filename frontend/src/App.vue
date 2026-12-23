<script setup>
import AppLayout from './components/AppLayout.vue'
import LeaveDialog from './components/portfolio/LeaveDialog.vue'
import SpaceWarpOverlay from './components/SpaceWarpOverlay.vue'
</script>

<template>
  <AppLayout>
    <RouterView />
  </AppLayout>
  <SpaceWarpOverlay />
  <!-- 주 화면과 종목 탭(처음 구성 담기)이 같은 창을 쓴다 -->
  <LeaveDialog />
</template>
