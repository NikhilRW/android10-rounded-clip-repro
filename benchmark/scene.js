import React, {useEffect, useRef} from 'react';
import {Animated, LogBox, ScrollView, Text, View} from 'react-native';

LogBox.ignoreAllLogs(true);

export default function RoundedBenchmark() {
  const progress = useRef(new Animated.Value(0)).current;
  const scroll = useRef(null);
  const viewportHeight = useRef(0);
  const contentHeight = useRef(0);
  const reportedScroll = useRef(false);
  useEffect(() => {
    const animation = Animated.loop(
      Animated.sequence([
        Animated.timing(progress, {toValue: 1, duration: 700, useNativeDriver: true}),
        Animated.timing(progress, {toValue: 0, duration: 700, useNativeDriver: true}),
      ]),
    );
    animation.start();
    let down = false;
    const scrolling = setInterval(() => {
      const distance = Math.min(
        Math.max(0, contentHeight.current - viewportHeight.current),
        viewportHeight.current * 0.75,
      );
      down = !down;
      scroll.current?.scrollTo({y: down ? distance : 0, animated: true});
    }, 1000);
    console.log('ROUNDED_BENCH_READY');
    return () => {
      clearInterval(scrolling);
      animation.stop();
    };
  }, [progress]);

  return (
    <ScrollView
      ref={scroll}
      onLayout={event => {
        viewportHeight.current = event.nativeEvent.layout.height;
      }}
      onContentSizeChange={(_, height) => {
        contentHeight.current = height;
      }}
      scrollEventThrottle={100}
      onScroll={event => {
        if (!reportedScroll.current && event.nativeEvent.contentOffset.y > 2) {
          reportedScroll.current = true;
          console.log('ROUNDED_BENCH_SCROLL_READY');
        }
      }}
      style={{flex: 1, backgroundColor: 'white'}}
      contentContainerStyle={{
        paddingTop: 40, paddingBottom: 40, paddingHorizontal: 16,
        flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between',
      }}>
      {Array.from({length: 60}, (_, index) => (
        <Animated.View
          key={index}
          style={{
            width: 170, height: 145, marginBottom: 20,
            borderRadius: 20, borderWidth: 3, borderColor: '#182c46',
            overflow: 'hidden', backgroundColor: index % 2 ? '#277bc0' : '#e05f3c',
            transform: [{translateX: progress.interpolate({
              inputRange: [0, 1], outputRange: [0, 8],
            })}],
          }}>
          <Text style={{color: 'white'}}>Animated card {index}</Text>
          <View style={{width: 190, height: 60, marginTop: 30, backgroundColor: '#f3bc35'}} />
        </Animated.View>
      ))}
    </ScrollView>
  );
}
