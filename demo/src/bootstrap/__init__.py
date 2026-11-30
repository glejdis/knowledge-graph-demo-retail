"""Bootstrap job: creates everything that ARM cannot deploy, by running the two builds in order.

    ../foundry_iq   the knowledge in Foundry IQ (steps 1 to 5)
    ../agent        the agent in Foundry Agent Service (step 6)

This package holds the entry point (`python -m bootstrap`) and what both builds share: the settings and the retry
helper.
"""
