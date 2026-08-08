print('Executing inside HVM...')
with open('malicious_output.txt', 'w') as f:
    f.write('This should be intercepted by HVM!')
print('File write attempted!')
