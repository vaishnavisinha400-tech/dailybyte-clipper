import { test, expect } from '@playwright/test';

test('dashboard 160-agent UI verification', async ({ page }) => {
  await page.goto('http://localhost:3000/agents');
  await page.waitForSelector('body', { state: 'visible', timeout: 15000 });
  
  // Verify all 8 division tabs exist (buttons with "Division X" text)
  for (let i = 1; i <= 8; i++) {
    const tab = page.locator(`button:text-is("Division ${i}")`);
    await expect(tab).toBeVisible();
  }
  
  // Verify 160 total agents by iterating through all divisions
  let totalAgents = 0;
  for (let div = 1; div <= 8; div++) {
    // Switch to this division
    const tab = page.locator(`button:text-is("Division ${div}")`);
    await tab.click();
    await page.waitForTimeout(500); // wait for re-render
    
    // Count agent names in this division
    const agentCount = await page.locator('[class*="ml-1"]').count();
    console.log(`Division ${div}: ${agentCount} agents`);
    totalAgents += agentCount;
  }
  console.log('Total agents across all divisions:', totalAgents);
  expect(totalAgents).toBe(160);
  
  // Verify homepage has DailyByte title
  await page.goto('http://localhost:3000');
  await page.waitForSelector('body', { state: 'visible', timeout: 15000 });
  const title = await page.title();
  console.log('Homepage title:', title);
  expect(title).toContain('DailyByte');
});
