"""Framework-free calculation core.

Nothing in ``app.core`` imports Flask, SQLAlchemy or anything that touches I/O.
Every function here is deterministic and unit-testable in isolation, which is
what lets the nutrition maths be verified independently of the web layer.

Modules:
  ``constants``   nutrient keys, meal types, categories, enumerations
  ``nutrition``   serving scaling, aggregation, carbohydrate budget, goal progress
  ``scoring``     the rule-based Meal Balance Score
  ``goals``       BMR/TDEE and recommended daily goals
  ``history``     seven-day window aggregation
  ``validation``  bounds table, cleaners, payload validators
"""
