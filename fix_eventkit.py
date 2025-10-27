"""
Fix for eventkit compatibility with Python 3.14
Run this once: python fix_eventkit.py
"""

import site
import os

# Find eventkit location
site_packages = site.getsitepackages()[0]
eventkit_util = os.path.join(site_packages, 'eventkit', 'util.py')

print(f"Patching: {eventkit_util}")

# Read the file
with open(eventkit_util, 'r') as f:
    content = f.read()

# Replace the problematic lines
old_code = """def get_event_loop():
    return asyncio.get_event_loop_policy().get_event_loop()"""

new_code = """def get_event_loop():
    try:
        return asyncio.get_event_loop_policy().get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop"""

if old_code in content:
    content = content.replace(old_code, new_code)
    
    # Write back
    with open(eventkit_util, 'w') as f:
        f.write(content)
    
    print("✅ Patched successfully!")
else:
    print("⚠️  Code pattern not found - eventkit might already be patched or version different")

print("\nNow test with: python -c \"import ib_insync; print('Success!')\"")
