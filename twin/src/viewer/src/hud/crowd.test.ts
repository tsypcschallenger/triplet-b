import { describe, expect, it } from 'vitest'
import { crowdMax, FIXED_MAX, residentsLine, residentsText } from './crowd'

const tunis = { crowd: { cars: 100, pedestrians: 200, max_cars: 389, max_pedestrians: 200, residents: 8002, residents_per_pedestrian: 40 }, population: { residents: 8002, year: 2020, source: 'GHS-POP R2023A' } }

describe('crowdMax', () => {
  it('keeps the two-block limits when the map names none', () => {
    expect(crowdMax({}, 'cars')).toBe(FIXED_MAX.cars)
    expect(crowdMax({}, 'pedestrians')).toBe(FIXED_MAX.pedestrians)
  })

  it('takes the city own limits, and has none for the other sliders', () => {
    expect(crowdMax(tunis, 'cars')).toBe(389)
    expect(crowdMax(tunis, 'pedestrians')).toBe(200)
    expect(crowdMax(tunis, 'fire_risk')).toBeNull()
  })
})

describe('residentsLine', () => {
  it('says how many people live there and how many each walker stands for', () => {
    expect(residentsLine(tunis, 200)).toBe('About 8,000 people live in this area (2020). Each walker stands for about 40.')
  })

  it('does not divide by zero, and is empty without a population', () => {
    expect(residentsLine(tunis, 0)).toBe('About 8,000 people live in this area (2020).')
    expect(residentsLine({}, 50)).toBeNull()
  })

  it('rounds the figure to tens', () => {
    expect(residentsText(7886)).toBe('7,890')
  })
})
